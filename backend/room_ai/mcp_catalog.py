from typing import Literal

import httpx
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel

from .services import Catalog

server = FastMCP("Room AI IKEA catalog")
Category = Literal["duvet_cover", "fitted_sheet", "bedspread", "throw", "cushion", "cushion_cover",
                   "faux_fur", "rug", "table_lamp", "floor_lamp", "bulb", "curtain", "wall_decor", "plant",
                   "storage", "headboard", "bed_frame", "nightstand", "side_table", "dresser", "shelf", "bench",
                   "mirror", "curtain_rod", "wall_light", "sofa", "armchair", "coffee_table", "media_unit",
                   "dining_table", "dining_chair", "sideboard", "pendant_light", "shower_curtain", "bath_mat",
                   "towels", "bath_storage", "other"]


class CatalogResult(BaseModel):
    products: list[dict]


@server.tool()
async def search_ikea(query: str, category: Category) -> CatalogResult:
    """Find up to 16 mainland IKEA China products with yuan (CNY) prices."""
    if not 1 <= len(query.strip()) <= 200:
        raise ValueError("Query must contain 1–200 characters")
    async with httpx.AsyncClient() as client:
        return CatalogResult(products=await Catalog(client).search(query, category))


if __name__ == "__main__":
    server.run(transport="stdio")
