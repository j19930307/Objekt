from dataclasses import dataclass


@dataclass
class Objekt:
    collection: str
    front_image: str
    back_image: str
    copies: int
    description: str
    transferable: str  # 可傳數量
    percentage: str  # 可傳率
    frontMedia: str
    event_name: str = ""
    event_slug: str = ""
    collection_id: str = ""
    background_color: str = ""
    member: str = ""
    season: str = ""

    def __str__(self):
        return f"""Collection: {self.collection}
        Collection ID: {self.collection_id}
        Member: {self.member}
        Season: {self.season}
        Front Image: {self.front_image}
        Back Image: {self.back_image}
        Copies: {self.copies}    
        Description: {self.description}
        Transferable: {self.transferable}
        Percentage: {self.percentage}
        Front Media: {self.frontMedia}
        Event Name: {self.event_name}
        Event Slug: {self.event_slug}
        Background Color: {self.background_color}"""
