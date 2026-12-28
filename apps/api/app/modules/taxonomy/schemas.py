from pydantic import BaseModel


class Place(BaseModel):
    id: int  # GeoNames id
    name: str
    country_code: str
    timezone: str
