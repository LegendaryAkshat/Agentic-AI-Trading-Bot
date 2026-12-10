"""Select the sentiment scorer shared by historical training and paper execution."""
import os


def scorer_for(provider):
    if provider == "openai":
        if not os.getenv("OPENAI_API_KEY"):
            raise ValueError("Set OPENAI_API_KEY in the repo .env")
        from sentiment.llm_analyzer import analyze_text

        return analyze_text
    if provider != "vader":
        raise ValueError(f"Unknown sentiment provider: {provider}")
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

    analyzer = SentimentIntensityAnalyzer()

    def score(text):
        value = analyzer.polarity_scores(text)["compound"]
        label = "Positive" if value >= .05 else "Negative" if value <= -.05 else "Neutral"
        return {"sentiment": label}

    return score
