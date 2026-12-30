import asyncio
import os
import re
from dataclasses import dataclass

import aiohttp
import discord
from discord import Option, InputTextStyle
from dotenv import load_dotenv

from constants import (
    ARTMS_MEMBERS,
    MEMBERS,
    MEMBERS_LOWER,
    SEASONS,
    CARD_NUMBER_REGEX,
    SEASONS_PREFIX,
    TRIPLES_MEMBER_CODES,
)
from objekt import Objekt

load_dotenv()
BOT_TOKEN = os.environ["BOT_TOKEN"]
MAX_CONCURRENT_REQUESTS = 8
API_TIMEOUT = aiohttp.ClientTimeout(total=15)

bot = discord.Bot()


@dataclass(frozen=True)
class ParsedCardNumber:
    raw: str
    normalized: str
    season: str
    collection: str


@bot.event
async def on_ready():
    """機器人啟動時執行，顯示登入訊息"""
    print(f'Logged in as {bot.user.name} ({bot.user.id})')
    print('Bot is ready to receive commands')


async def autocomplete_members(ctx: discord.AutocompleteContext):
    """當用戶輸入選項時，提供自動補全建議。"""
    query = ctx.value.lower()  # 取得用戶目前輸入的字串
    return [member for member in MEMBERS if member.lower().startswith(query)]  # 篩選出以目前輸入開頭的選項


async def autocomplete_unit_members(ctx: discord.AutocompleteContext):
    """提供 tripleS unit 成員自動補全建議。"""
    query = ctx.value.lower()
    unit_members = list(TRIPLES_MEMBER_CODES.values())
    selected_member = None

    options = getattr(ctx, "options", None)
    if isinstance(options, dict):
        selected_member = options.get("member1")

    if selected_member:
        unit_members = [member for member in unit_members if member.lower() != selected_member.lower()]

    return [member for member in unit_members if member.lower().startswith(query)]


@bot.slash_command(description="查詢 Objekt 資訊")
async def objekt(ctx: discord.ApplicationContext,
                 member: Option(str, description="請選擇成員",
                                autocomplete=discord.utils.basic_autocomplete(autocomplete_members)),
                 cards: Option(str, description="請輸入卡號 (可查詢多筆)", required=True)):
    """處理單筆 Objekt 查詢"""

    parsed_cards = parse_card_numbers(cards)
    if not parsed_cards:
        await ctx.respond("卡號輸入錯誤")
    else:
        await ctx.defer()
        query_items = [
            (
                f"{member} {parsed_card.normalized.upper()}",
                f"{parsed_card.season}-{member.lower()}-{parsed_card.collection}",
            )
            for parsed_card in parsed_cards
        ]
        fetched_objekts, error_message = await fetch_objekts_concurrently(query_items)

        for group in group_objekts_for_display(fetched_objekts):
            await ctx.respond(view=create_objekt_group_view(group))
        if error_message:
            await ctx.respond("\n".join(error_message))


@bot.slash_command(description="查詢多筆 Objekt 資訊")
async def objekts(ctx: discord.ApplicationContext):
    """顯示查詢多筆 Objekt 資訊的對話框"""
    await ctx.send_modal(SearchModal())


@bot.slash_command(description="查詢 Unit Objekt 資訊")
async def unit(ctx: discord.ApplicationContext,
               member1: Option(str, description="請選擇第一位成員",
                               autocomplete=discord.utils.basic_autocomplete(autocomplete_unit_members)),
               member2: Option(str, description="請選擇第二位成員",
                               autocomplete=discord.utils.basic_autocomplete(autocomplete_unit_members)),
               card: Option(str, description="請輸入 unit 卡號，例如 cc602", required=True)):
    """依兩位 unit 成員與卡號查詢對應的 Objekt 資訊"""
    normalized_card = normalize_card_number(card)
    if normalized_card is None:
        await ctx.respond("卡號輸入錯誤")
        return

    first_code = get_triples_member_code(member1)
    second_code = get_triples_member_code(member2)
    if first_code is None or second_code is None:
        await ctx.respond("成員輸入錯誤")
        return
    if first_code == second_code:
        await ctx.respond("請選擇兩位不同成員")
        return

    parsed_card = parse_card_number(normalized_card)
    if parsed_card is None:
        await ctx.respond("卡號輸入錯誤")
        return

    slug = build_unit_slug(parsed_card, first_code, second_code)
    combo_label = format_unit_combo_label(first_code, second_code)

    await ctx.defer()

    try:
        objekt = await get_objekt_info_by_slug(slug)
        await ctx.respond(
            view=create_objekt_view(objekt, title=f"{parsed_card.normalized.upper()} {combo_label}")
        )
    except Exception as e:
        await ctx.respond(f"{slug}: {e}")


@bot.listen('on_message')
async def on_message(message):
    """監聽訊息，若提及機器人則處理查詢"""
    await listen_message(message)


class SearchModal(discord.ui.DesignerModal):
    """Discord Components V2 DesignerModal，支援成員下拉多選與自訂多行查詢"""

    def __init__(self):
        self.triples_select = discord.ui.Select(
            placeholder="選擇 tripleS 成員（可多選）",
            min_values=1,
            max_values=len(TRIPLES_MEMBER_CODES),
            required=False,
            options=[
                discord.SelectOption(label=f"{code.upper()} {name}", value=name)
                for code, name in TRIPLES_MEMBER_CODES.items()
            ],
        )
        self.artms_select = discord.ui.Select(
            placeholder="選擇 ARTMS 成員（可多選）",
            min_values=1,
            max_values=len(ARTMS_MEMBERS),
            required=False,
            options=[
                discord.SelectOption(label=name, value=name)
                for name in ARTMS_MEMBERS
            ],
        )
        self.cards_input = discord.ui.InputText(
            style=InputTextStyle.short,
            placeholder="例如：dd323-dd325 或 b208 c315",
            required=False,
        )
        self.custom_input = discord.ui.InputText(
            style=InputTextStyle.long,
            placeholder="JiWoo b208 c315\nChaeYeon c315,b207,b208",
            required=False,
        )
        super().__init__(
            discord.ui.Label(
                "tripleS 成員",
                self.triples_select,
                description="可多選，搭配下方「卡號」欄使用",
            ),
            discord.ui.Label(
                "ARTMS 成員",
                self.artms_select,
                description="可多選，搭配下方「卡號」欄使用",
            ),
            discord.ui.Label(
                "卡號",
                self.cards_input,
                description="支援多筆與區間（如 dd323-dd325）",
            ),
            discord.ui.Label(
                "自訂多行查詢（選填）",
                self.custom_input,
                description="不同成員查不同卡號或直接貼上清單時使用",
            ),
            title="查詢多筆 Objekt 資訊",
        )

    async def callback(self, interaction: discord.Interaction):
        """處理使用者輸入後的回應"""
        selected_members = list(self.triples_select.values) + list(self.artms_select.values)
        cards_text = (self.cards_input.value or "").strip()
        custom_text = (self.custom_input.value or "").strip()

        if selected_members and not cards_text:
            await interaction.response.send_message(
                "已選擇成員，請同時填寫「卡號」欄位。", ephemeral=True
            )
            return
        if cards_text and not selected_members and not custom_text:
            await interaction.response.send_message(
                "已輸入卡號，請至少選擇一位成員（或改填下方自訂多行查詢）。", ephemeral=True
            )
            return

        lines: list[str] = []
        if selected_members and cards_text:
            lines.append(f"{' '.join(selected_members)} {cards_text}")
        if custom_text:
            lines.append(custom_text)

        if not lines:
            await interaction.response.send_message(
                "請至少選擇成員與卡號，或填寫自訂多行查詢。", ephemeral=True
            )
            return

        input_text = "\n".join(lines)
        await interaction.response.send_message(f"{input_text}\n-# ⏳ 查詢中，請稍後...")
        sent_message = await interaction.original_response()
        try:
            await send_objekt_info_to_discord(message=sent_message, input_text=input_text)
        finally:
            try:
                await sent_message.edit(content=input_text)
            except discord.HTTPException:
                pass


async def get_objekt_info(
    season: str,
    member: str,
    collection: str,
    session: aiohttp.ClientSession | None = None,
) -> Objekt:
    """從 API 獲取 Objekt 資訊"""
    return await get_objekt_info_by_slug(f"{season}-{member}-{collection}", session=session)


async def get_objekt_info_by_slug(
    slug: str,
    session: aiohttp.ClientSession | None = None,
) -> Objekt:
    """從完整 slug 非同步獲取 Objekt 資訊。"""
    if session is None:
        async with aiohttp.ClientSession(timeout=API_TIMEOUT) as temp_session:
            return await get_objekt_info_by_slug(slug, session=temp_session)

    metadata_url = f"https://apollo.cafe/api/objekts/metadata/{slug}"
    by_slug_url = f"https://apollo.cafe/api/objekts/by-slug/{slug}"

    async def fetch_json(url: str):
        async with session.get(url) as response:
            status = response.status
            payload = await response.json() if status == 200 else None
            return status, payload

    (metadata_status, metadata), (by_slug_status, by_slug) = await asyncio.gather(
        fetch_json(metadata_url),
        fetch_json(by_slug_url),
    )

    if metadata_status != 200 or by_slug_status != 200:
        raise Exception(
            f"API 回應錯誤 (metadata: {metadata_status}) (by_slug: {by_slug_status})"
        )

    data = metadata.get("data", {})
    description = data.get("description", "")
    event_data = data.get("event") or {}
    event_name = event_data.get("name", "")
    event_slug = event_data.get("slug", "")

    return Objekt(
        collection=by_slug["collectionNo"],
        front_image=by_slug["frontImage"],
        back_image=by_slug["backImage"],
        copies=metadata["total"],
        description=description,
        transferable=metadata["transferable"],
        percentage=metadata["percentage"],
        frontMedia=by_slug["frontMedia"],
        event_name=event_name,
        event_slug=event_slug,
        collection_id=by_slug.get("collectionId") or "",
        background_color=by_slug.get("backgroundColor") or "",
        member=by_slug.get("member") or "",
        season=by_slug.get("season") or "",
    )


async def fetch_objekts_concurrently(
    query_items: list[tuple[str, str]],
) -> tuple[list[Objekt], list[str]]:
    """併發查詢多筆 Objekt，保留原始順序並彙整錯誤訊息。"""
    if not query_items:
        return [], []

    semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

    async with aiohttp.ClientSession(timeout=API_TIMEOUT) as session:
        async def fetch_one(slug: str) -> Objekt:
            async with semaphore:
                return await get_objekt_info_by_slug(slug, session=session)

        results = await asyncio.gather(
            *(fetch_one(slug) for _, slug in query_items),
            return_exceptions=True,
        )

    fetched_objekts: list[Objekt] = []
    error_messages: list[str] = []
    for (label, _), result in zip(query_items, results):
        if isinstance(result, Exception):
            error_messages.append(f"{label}: {result}")
        elif result is None:
            error_messages.append(f"{label} 查無資訊")
        else:
            fetched_objekts.append(result)

    return fetched_objekts, error_messages


def parse_hex_color(color_value: str) -> discord.Colour | None:
    """將 #RRGGBB 色碼轉換為 discord.Colour。"""
    if not color_value:
        return None
    cleaned = color_value.strip().lstrip("#")
    if len(cleaned) != 6:
        return None
    try:
        return discord.Colour(int(cleaned, 16))
    except ValueError:
        return None


def format_count(value) -> str:
    """格式化數量顯示，加上千分位逗號。"""
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, str) and value.isdigit():
        return f"{int(value):,}"
    return str(value)


def build_stats_text(objekt: Objekt, include_collection: bool = False) -> str:
    """組合發行量與可傳量文字；可傳率為 100% 時不顯示可傳資訊。"""
    copies_text = format_count(objekt.copies)
    prefix = f"**{objekt.collection}** · " if include_collection else ""
    if str(objekt.copies) == str(objekt.transferable):
        return f"{prefix}**發行量** {copies_text}"
    transferable_text = format_count(objekt.transferable)
    return f"{prefix}**發行量** {copies_text} · **可傳量** {transferable_text}（{objekt.percentage}%）"


def build_media_items(objekt: Objekt) -> list[discord.MediaGalleryItem]:
    """收集卡片的正反面圖片與動態媒體。"""
    media_items: list[discord.MediaGalleryItem] = []
    if objekt.front_image and objekt.front_image.strip():
        media_items.append(discord.MediaGalleryItem(objekt.front_image, description="Front"))
    if objekt.back_image and objekt.back_image.strip():
        media_items.append(discord.MediaGalleryItem(objekt.back_image, description="Back"))
    if objekt.frontMedia and objekt.frontMedia.strip():
        media_items.append(discord.MediaGalleryItem(objekt.frontMedia, description="Front Media"))
    return media_items


def build_event_components(objekt: Objekt) -> list[discord.ui.ViewItem]:
    """建立底部的活動分隔線與活動區塊。"""
    if not (objekt.event_name and objekt.event_name.strip()):
        return []

    components: list[discord.ui.ViewItem] = [
        discord.ui.Separator(divider=True, spacing=discord.SeparatorSpacingSize.small)
    ]
    if objekt.event_slug and objekt.event_slug.strip():
        components.append(
            discord.ui.Section(
                discord.ui.TextDisplay(f"**{objekt.event_name}**"),
                accessory=discord.ui.Button(
                    style=discord.ButtonStyle.link,
                    label="查看活動",
                    url=f"https://apollo.cafe/events/{objekt.event_slug}",
                ),
            )
        )
    else:
        components.append(discord.ui.TextDisplay(f"**活動** {objekt.event_name}"))
    return components


def group_objekts_for_display(objekts: list[Objekt], max_group_size: int = 5) -> list[list[Objekt]]:
    """將同成員且同活動的 Objekt 合併分組，並限制每組張數避免超過 Discord 元件上限。"""
    grouped: list[list[Objekt]] = []
    key_to_group: dict[tuple[str, str], list[Objekt]] = {}

    for objekt in objekts:
        member_key = objekt.member.strip().lower()
        event_key = objekt.event_slug.strip().lower()
        if member_key and event_key:
            group_key = (member_key, event_key)
            if group_key not in key_to_group:
                key_to_group[group_key] = []
                grouped.append(key_to_group[group_key])
            key_to_group[group_key].append(objekt)
        else:
            grouped.append([objekt])

    result: list[list[Objekt]] = []
    for group in grouped:
        for i in range(0, len(group), max_group_size):
            result.append(group[i:i + max_group_size])
    return result


def create_objekt_view(objekt: Objekt, title: str | None = None) -> discord.ui.DesignerView:
    """建立單張 Objekt 的 Discord Components V2 DesignerView。"""
    heading = title or objekt.collection_id or objekt.collection
    header_parts = [f"### {heading}", build_stats_text(objekt)]
    if objekt.description and objekt.description.strip():
        header_parts.append(objekt.description.strip())

    container_items: list[discord.ui.ViewItem] = [
        discord.ui.TextDisplay("\n\n".join(header_parts))
    ]

    media_items = build_media_items(objekt)
    if media_items:
        container_items.append(discord.ui.MediaGallery(*media_items))

    container_items.extend(build_event_components(objekt))

    container = discord.ui.Container(
        *container_items,
        color=parse_hex_color(objekt.background_color),
    )
    return discord.ui.DesignerView(container, timeout=None, store=False)


def create_objekt_group_view(objekts: list[Objekt]) -> discord.ui.DesignerView:
    """建立單張或同成員同活動合併的 DesignerView。"""
    if len(objekts) == 1:
        return create_objekt_view(objekts[0])

    first = objekts[0]
    seasons = list(dict.fromkeys(o.season.strip() for o in objekts if o.season and o.season.strip()))
    collections_label = "、".join(o.collection for o in objekts)
    if len(seasons) == 1 and first.member:
        heading = f"{seasons[0]} {first.member}（{collections_label}）"
    elif first.member:
        heading = f"{first.member}（{collections_label}）"
    else:
        heading = collections_label

    descriptions = [o.description.strip() for o in objekts if o.description and o.description.strip()]
    shared_description = (
        descriptions[0]
        if len(descriptions) == len(objekts) and len(set(descriptions)) == 1
        else ""
    )

    header_parts = [f"### {heading}"]
    if shared_description:
        header_parts.append(shared_description)

    container_items: list[discord.ui.ViewItem] = [
        discord.ui.TextDisplay("\n\n".join(header_parts)),
        discord.ui.Separator(divider=True, spacing=discord.SeparatorSpacingSize.small),
    ]

    for objekt in objekts:
        card_lines = [build_stats_text(objekt, include_collection=True)]
        if not shared_description and objekt.description and objekt.description.strip():
            card_lines.append(objekt.description.strip())
        container_items.append(discord.ui.TextDisplay("\n".join(card_lines)))

        media_items = build_media_items(objekt)
        if media_items:
            container_items.append(discord.ui.MediaGallery(*media_items))

    container_items.extend(build_event_components(first))

    container = discord.ui.Container(
        *container_items,
        color=parse_hex_color(first.background_color),
    )
    return discord.ui.DesignerView(container, timeout=None, store=False)


async def listen_message(message):
    """處理使用者發送的訊息，並回應 Objekt 資訊"""
    # 排除 @everyone 或 @here
    if message.mention_everyone:
        return
    # 排除機器人本身的訊息，避免無限循環
    if message.author == bot.user:
        return
    # 確認訊息內容中是否主動 @bot
    if bot.user.mention not in message.content:
        return
    processing_message = await message.channel.send("處理中，請稍後...")
    await send_objekt_info_to_discord(message=message, input_text=remove_mentions(message))
    await processing_message.delete()


async def send_objekt_info_to_discord(message, input_text: str):
    """解析輸入內容並發送 Objekt 資訊至 Discord"""
    member_cards, error_message = await parse_message(content=input_text)
    if not member_cards:
        error_message.append("輸入內容無法解析")
    else:
        query_items = [
            (
                f"{name} {parsed_card.normalized.upper()}",
                f"{parsed_card.season}-{name}-{parsed_card.collection}",
            )
            for name, parsed_cards in member_cards.items()
            for parsed_card in parsed_cards
        ]
        fetched_objekts, fetch_errors = await fetch_objekts_concurrently(query_items)
        error_message.extend(fetch_errors)

        for group in group_objekts_for_display(fetched_objekts):
            await message.reply(view=create_objekt_group_view(group), mention_author=False)
    if error_message:  # 如果有錯誤訊息
        await message.reply(content="\n".join(error_message), mention_author=False)


async def parse_message(content: str):
    """
    解析訊息內容，提取成員名稱與對應的卡號。

    參數:
        content (str): 訊息內容，每行可能包含成員名稱與卡號。

    回傳:
        tuple[dict[str, list[ParsedCardNumber]], list[str]]:
            - member_cards: 字典，key 為成員名稱 (小寫)，value 為該成員的已解析卡號列表。
            - error_message: 錯誤訊息列表，包含無法解析的行或錯誤的名稱資訊。
    """

    member_cards = {}  # 存儲解析出的成員名稱及其對應的卡號
    error_message = []  # 存儲錯誤訊息

    for line in content.lower().strip().split("\n"):  # 逐行處理輸入內容
        # 移除逗號並分割成單字
        clean_line = line.replace(',', ' ')
        parts = clean_line.strip().split()

        names = []
        parsed_cards = []
        line_has_error = False

        for part in parts:
            if part in MEMBERS_LOWER:
                names.append(part)
            else:
                expanded_cards = parse_card_token(part)
                if expanded_cards is None:
                    error_message.append(f"{line} 名字或卡號輸入錯誤")
                    line_has_error = True
                    break
                parsed_cards.extend(expanded_cards)

        if line_has_error:
            continue

        for name in names:
            member_cards.setdefault(name, []).extend(parsed_cards)  # 將卡號存入對應成員的列表中

    return member_cards, error_message  # 回傳解析結果與錯誤訊息


def parse_card_number(card_number):
    """解析單一卡號並回傳標準化後的資訊。"""
    card_info = parse_card_reference(card_number)
    if card_info is None:
        return None

    normalized, prefix, _, suffix = card_info
    season = SEASONS[SEASONS_PREFIX.index(prefix)]
    collection = f"{normalized[len(prefix):-1]}{suffix}"

    return ParsedCardNumber(
        raw=card_number,
        normalized=normalized,
        season=season,
        collection=collection,
    )


def parse_card_token(card_token):
    """解析單一卡號或卡號區間。"""
    if "-" not in card_token:
        parsed_card = parse_card_number(card_token)
        if parsed_card is None:
            return None
        return [parsed_card]

    range_parts = card_token.split("-")
    if len(range_parts) != 2:
        return None

    start_info = parse_card_reference(range_parts[0])
    end_info = parse_card_reference(range_parts[1])
    if start_info is None or end_info is None:
        return None

    _, start_prefix, start_number, start_suffix = start_info
    _, end_prefix, end_number, end_suffix = end_info
    if start_prefix != end_prefix or start_suffix != end_suffix or start_number > end_number:
        return None

    return [
        parse_card_number(f"{start_prefix}{number:03d}{start_suffix}")
        for number in range(start_number, end_number + 1)
    ]


def parse_card_reference(card_number):
    """解析卡號基本資訊，供單卡與區間共用。"""
    normalized = normalize_card_number(card_number)
    if normalized is None:
        return None

    match = re.fullmatch(CARD_NUMBER_REGEX, normalized)
    if not match:
        return None

    prefix = match.group(1)
    suffix = normalized[-1]
    number = int(normalized[len(prefix):-1])
    return normalized, prefix, number, suffix


def parse_card_numbers(cards: str):
    """從輸入字串提取並解析多個卡號。"""
    parsed_cards = []
    for part in cards.lower().replace(',', ' ').strip().split():
        expanded_cards = parse_card_token(part)
        if expanded_cards is None:
            return None
        parsed_cards.extend(expanded_cards)
    return parsed_cards


def normalize_card_number(card_number):
    """標準化卡號格式；若格式錯誤則回傳 None。"""
    normalized = card_number.lower().strip()
    if not re.fullmatch(CARD_NUMBER_REGEX, normalized):
        return None
    if normalized.endswith(('a', 'z')):
        return normalized
    return f"{normalized}z"


def remove_mentions(message):
    """訊息內容移除 @bot 的部分"""
    content = message.content
    for mention in message.mentions:
        if mention == bot.user:
            content = content.replace(mention.mention, "").strip()  # 移除 @bot 並去除前後空白
    return content


def build_unit_slug(parsed_card: ParsedCardNumber, left_code: str, right_code: str):
    """依 unit 成員代碼組合完整 slug。"""
    first_code, second_code = sort_unit_member_codes(left_code, right_code)
    return f"{parsed_card.season}-{first_code}-x-{second_code}-{parsed_card.collection}"


def get_triples_member_code(member_name: str):
    """依 tripleS 成員名稱取得對應 s 編號。"""
    normalized_name = member_name.strip().lower()
    for code, name in TRIPLES_MEMBER_CODES.items():
        if name.lower() == normalized_name:
            return code
    return None


def format_unit_combo_label(left_code: str, right_code: str):
    """將 unit 成員代碼轉成易讀名稱。"""
    first_code, second_code = sort_unit_member_codes(left_code, right_code)
    first_member = TRIPLES_MEMBER_CODES.get(first_code, first_code)
    second_member = TRIPLES_MEMBER_CODES.get(second_code, second_code)
    return f"{first_code.upper()} {first_member} x {second_code.upper()} {second_member}"


def sort_unit_member_codes(first_code: str, second_code: str):
    """依 s 編號大小排序 unit 成員代碼。"""
    return tuple(sorted((first_code, second_code), key=lambda code: int(code[1:])))


bot.run(BOT_TOKEN)
