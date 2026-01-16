"""
Surveys API - Provides VDS survey data for the map visualization
"""

from fastapi import APIRouter, HTTPException
from typing import List, Dict, Any, Optional
from pydantic import BaseModel
import httpx
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/surveys", tags=["surveys"])

# Elasticsearch configuration
ES_URL = "http://localhost:9200"
ES_INDEX = "vds-metadata"


class GeoLocation(BaseModel):
    lat: float
    lon: float


class Survey(BaseModel):
    id: str
    file_path: str
    dimensions: Optional[int] = None
    volume_type: Optional[str] = None
    file_size: Optional[int] = None
    geo_location: Optional[GeoLocation] = None


class SurveyGeoResponse(BaseModel):
    surveys: List[Dict[str, Any]]
    total: int


@router.get("/geo", response_model=SurveyGeoResponse)
async def get_surveys_with_geo():
    """
    Get all VDS surveys that have geo-location data.
    Used by the Survey Map component.
    """
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{ES_URL}/{ES_INDEX}/_search",
                json={
                    "query": {
                        "exists": {"field": "geo_location"}
                    },
                    "size": 10000,
                    "_source": [
                        "file_path",
                        "dimensions", 
                        "volume_type",
                        "file_size",
                        "geo_location",
                        "coordinate_system.crsWkt"
                    ]
                },
                headers={"Content-Type": "application/json"}
            )
            
            if response.status_code != 200:
                logger.error(f"Elasticsearch error: {response.status_code} - {response.text}")
                raise HTTPException(
                    status_code=502,
                    detail=f"Elasticsearch returned error: {response.status_code}"
                )
            
            data = response.json()
            hits = data.get("hits", {}).get("hits", [])
            total = data.get("hits", {}).get("total", {}).get("value", 0)
            
            surveys = []
            for hit in hits:
                source = hit.get("_source", {})
                surveys.append({
                    "id": hit.get("_id"),
                    "file_path": source.get("file_path", ""),
                    "dimensions": source.get("dimensions"),
                    "volume_type": source.get("volume_type"),
                    "file_size": source.get("file_size"),
                    "geo_location": source.get("geo_location")
                })
            
            logger.info(f"Returning {len(surveys)} surveys with geo-location")
            return SurveyGeoResponse(surveys=surveys, total=total)
            
    except httpx.RequestError as e:
        logger.error(f"Failed to connect to Elasticsearch: {e}")
        raise HTTPException(
            status_code=503,
            detail="Elasticsearch is not available. Make sure it's running at localhost:9200"
        )
    except Exception as e:
        logger.error(f"Error fetching surveys: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/stats")
async def get_survey_stats():
    """
    Get statistics about the VDS survey collection.
    """
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            # Get total count and geo count
            response = await client.post(
                f"{ES_URL}/{ES_INDEX}/_search",
                json={
                    "size": 0,
                    "aggs": {
                        "total_count": {"value_count": {"field": "_id"}},
                        "geo_count": {
                            "filter": {"exists": {"field": "geo_location"}},
                            "aggs": {"count": {"value_count": {"field": "_id"}}}
                        },
                        "by_dimensions": {
                            "terms": {"field": "dimensions", "size": 10}
                        },
                        "regions": {
                            "filter": {"exists": {"field": "geo_location"}},
                            "aggs": {
                                "geo_grid": {
                                    "geohash_grid": {
                                        "field": "geo_location",
                                        "precision": 2
                                    }
                                }
                            }
                        }
                    }
                },
                headers={"Content-Type": "application/json"}
            )
            
            if response.status_code != 200:
                raise HTTPException(status_code=502, detail="Elasticsearch error")
            
            data = response.json()
            aggs = data.get("aggregations", {})
            
            return {
                "total_surveys": data.get("hits", {}).get("total", {}).get("value", 0),
                "geo_located": aggs.get("geo_count", {}).get("count", {}).get("value", 0),
                "by_dimensions": [
                    {"dimensions": b["key"], "count": b["doc_count"]}
                    for b in aggs.get("by_dimensions", {}).get("buckets", [])
                ]
            }
            
    except httpx.RequestError as e:
        logger.error(f"Failed to connect to Elasticsearch: {e}")
        raise HTTPException(status_code=503, detail="Elasticsearch not available")
    except Exception as e:
        logger.error(f"Error fetching stats: {e}")
        raise HTTPException(status_code=500, detail=str(e))
