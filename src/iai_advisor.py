"""
InteractivAI Advisor - Context-Aware Labeling Recommendations

Provides tailored InteractivAI recommendations based on:
- Survey characteristics (size, depth, data quality)
- User's specific question/goal
- Best practices documentation

Combines VDS survey analysis with documentation search.
"""

import logging
from typing import Dict, Any, Optional, List
from dataclasses import dataclass

logger = logging.getLogger("iai-advisor")

# Import doc search
try:
    from doc_search import search_documentation
except ImportError:
    def search_documentation(*args, **kwargs):
        return {"error": "Documentation search not available"}


@dataclass
class SurveyCharacteristics:
    """Analyzed characteristics of a seismic survey"""
    survey_id: str
    survey_name: str
    
    # Dimensions
    inline_count: int
    crossline_count: int
    sample_count: int
    total_traces: int
    
    # Ranges
    inline_range: tuple
    crossline_range: tuple
    depth_range: tuple
    
    # Size classification
    size_category: str  # small, medium, large, very_large
    
    # Data quality indicators (if available)
    has_stats: bool = False
    data_range: Optional[tuple] = None
    mean_amplitude: Optional[float] = None
    std_amplitude: Optional[float] = None
    
    def to_context_string(self) -> str:
        """Generate a context string for documentation search"""
        context_parts = [
            f"Survey: {self.survey_name}",
            f"Size: {self.size_category} ({self.inline_count} inlines × {self.crossline_count} crosslines)",
            f"Depth: {self.depth_range[0]} to {self.depth_range[1]}ms",
        ]
        
        if self.has_stats:
            context_parts.append(f"Data range: {self.data_range}")
            
        return " | ".join(context_parts)


def classify_survey_size(inline_count: int, crossline_count: int) -> str:
    """Classify survey size based on trace count"""
    total_traces = inline_count * crossline_count
    
    if total_traces < 100_000:
        return "small"
    elif total_traces < 500_000:
        return "medium"
    elif total_traces < 2_000_000:
        return "large"
    else:
        return "very_large"


def analyze_survey(survey_info: Dict[str, Any], global_stats: Optional[Dict[str, Any]] = None) -> SurveyCharacteristics:
    """Analyze survey characteristics from VDS survey info"""
    
    # Extract basic info
    survey_id = survey_info.get("id", survey_info.get("survey_id", "unknown"))
    survey_name = survey_info.get("name", survey_id)
    
    # Extract ranges
    inline_range = tuple(survey_info.get("inline_range", [0, 0]))
    crossline_range = tuple(survey_info.get("crossline_range", [0, 0]))
    sample_range = tuple(survey_info.get("sample_range", [0, 0]))
    
    # Calculate counts
    inline_count = inline_range[1] - inline_range[0] + 1 if inline_range[1] > inline_range[0] else 0
    crossline_count = crossline_range[1] - crossline_range[0] + 1 if crossline_range[1] > crossline_range[0] else 0
    sample_count = sample_range[1] - sample_range[0] + 1 if sample_range[1] > sample_range[0] else 0
    
    # Classify size
    size_category = classify_survey_size(inline_count, crossline_count)
    
    # Build characteristics
    characteristics = SurveyCharacteristics(
        survey_id=survey_id,
        survey_name=survey_name,
        inline_count=inline_count,
        crossline_count=crossline_count,
        sample_count=sample_count,
        total_traces=inline_count * crossline_count,
        inline_range=inline_range,
        crossline_range=crossline_range,
        depth_range=sample_range,
        size_category=size_category
    )
    
    # Add statistics if available
    if global_stats and "statistics" in global_stats:
        stats = global_stats["statistics"]
        characteristics.has_stats = True
        characteristics.data_range = (
            stats.get("raw_min", stats.get("min")),
            stats.get("raw_max", stats.get("max"))
        )
        characteristics.mean_amplitude = stats.get("mean")
        characteristics.std_amplitude = stats.get("std")
    
    return characteristics


def get_labeling_recommendations(
    characteristics: SurveyCharacteristics,
    feature_type: Optional[str] = None,
    user_question: Optional[str] = None
) -> Dict[str, Any]:
    """Get labeling recommendations based on survey characteristics"""
    
    recommendations = {
        "survey_context": {
            "survey_id": characteristics.survey_id,
            "survey_name": characteristics.survey_name,
            "size_category": characteristics.size_category,
            "dimensions": f"{characteristics.inline_count} inlines × {characteristics.crossline_count} crosslines",
            "depth_range": f"{characteristics.depth_range[0]} to {characteristics.depth_range[1]}ms",
            "total_traces": characteristics.total_traces
        },
        "recommended_strategy": None,
        "strategy_rationale": None,
        "specific_tips": [],
        "documentation_references": []
    }
    
    # Determine recommended strategy based on survey size
    if characteristics.size_category == "small":
        recommendations["recommended_strategy"] = "Focused Labeling"
        recommendations["strategy_rationale"] = (
            f"Your survey is relatively small ({characteristics.total_traces:,} traces). "
            "A focused labeling approach will be efficient and allow you to thoroughly "
            "label features of interest without excessive time investment."
        )
        search_query = "focused labeling strategy small survey"
        
    elif characteristics.size_category == "medium":
        recommendations["recommended_strategy"] = "Regional or Focused (depending on feature)"
        recommendations["strategy_rationale"] = (
            f"Your medium-sized survey ({characteristics.total_traces:,} traces) can support either approach. "
            "Use Regional for survey-wide features (fault networks), Focused for localized features (reservoirs)."
        )
        search_query = "labeling strategy regional focused features"
        
    elif characteristics.size_category in ["large", "very_large"]:
        recommendations["recommended_strategy"] = "Regional with Sparse Labeling"
        recommendations["strategy_rationale"] = (
            f"Your large survey ({characteristics.total_traces:,} traces) benefits from Regional labeling "
            "combined with Sparse (Targeted) labeling to efficiently cover the survey without exhaustive labeling."
        )
        search_query = "regional labeling sparse targeted large survey"
    
    # Add feature-specific recommendations
    if feature_type:
        feature_lower = feature_type.lower()
        if "fault" in feature_lower:
            recommendations["specific_tips"].extend([
                "Label fault thickness to capture the fault plane plus truncations on each side",
                "For fault networks, use Regional strategy with representative coverage",
                "Consider using Sparse Labeling for fault networks in large surveys"
            ])
            search_query += " fault labeling"
        elif "reservoir" in feature_lower or "geobody" in feature_lower:
            recommendations["specific_tips"].extend([
                "Use Focused labeling strategy for isolated reservoir bodies",
                "Label the complete feature set, not just parts",
                "Capture the feature plus small adjacent seismic context"
            ])
            search_query += " geobody reservoir labeling"
        elif "horizon" in feature_lower:
            recommendations["specific_tips"].extend([
                "For continuous horizons, Regional labeling works well",
                "Label consistently across the survey for best results"
            ])
            search_query += " horizon labeling"
    
    # Add user question context
    if user_question:
        search_query = f"{user_question} {search_query}"
    
    # Search documentation for supporting references
    doc_results = search_documentation(search_query, top_k=3)
    
    if doc_results.get("results"):
        for result in doc_results["results"]:
            recommendations["documentation_references"].append({
                "content": result["content"][:500] + "..." if len(result["content"]) > 500 else result["content"],
                "citation": result["citation"],
                "page": result["page"]
            })
    
    return recommendations


def get_interactivai_advice(
    survey_info: Dict[str, Any],
    question: str,
    feature_type: Optional[str] = None,
    global_stats: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Main entry point for InteractivAI advice.
    
    Args:
        survey_info: VDS survey info dict
        question: User's question about InteractivAI
        feature_type: Optional specific feature type (fault, reservoir, horizon)
        global_stats: Optional global statistics from compute_global_stats
        
    Returns:
        Contextual advice with recommendations and citations
    """
    
    # Analyze survey
    characteristics = analyze_survey(survey_info, global_stats)
    
    # Determine if this is a labeling question
    labeling_keywords = ["label", "labeling", "labelling", "train", "training", "strategy", "approach"]
    is_labeling_question = any(kw in question.lower() for kw in labeling_keywords)
    
    if is_labeling_question:
        # Get labeling-specific recommendations
        recommendations = get_labeling_recommendations(
            characteristics,
            feature_type=feature_type,
            user_question=question
        )
        
        return {
            "advice_type": "labeling_strategy",
            "survey_context": recommendations["survey_context"],
            "recommendation": {
                "strategy": recommendations["recommended_strategy"],
                "rationale": recommendations["strategy_rationale"],
                "specific_tips": recommendations["specific_tips"]
            },
            "documentation_references": recommendations["documentation_references"],
            "citation_note": "Recommendations based on InteractivAI documentation and survey characteristics."
        }
    
    else:
        # General InteractivAI question - search docs with survey context
        search_query = f"{question} {characteristics.size_category} survey"
        doc_results = search_documentation(search_query, top_k=5)
        
        return {
            "advice_type": "general_guidance",
            "survey_context": {
                "survey_id": characteristics.survey_id,
                "survey_name": characteristics.survey_name,
                "size_category": characteristics.size_category,
                "dimensions": f"{characteristics.inline_count} inlines × {characteristics.crossline_count} crosslines"
            },
            "query": question,
            "results": doc_results.get("results", []),
            "sources": doc_results.get("sources", []),
            "citation_note": "Information retrieved from InteractivAI documentation."
        }


# For testing
if __name__ == "__main__":
    # Test with mock survey info
    test_survey = {
        "id": "test_survey",
        "name": "Test Survey 3D",
        "inline_range": [1000, 1500],
        "crossline_range": [2000, 2800],
        "sample_range": [0, 4000]
    }
    
    import json
    
    result = get_interactivai_advice(
        survey_info=test_survey,
        question="How should I label faults in this survey?",
        feature_type="fault"
    )
    
    print(json.dumps(result, indent=2))
