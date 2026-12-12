"""Persuasion-psychology knowledge base.

Sources: Cialdini (Influence, Pre-Suasion), Kahneman & Tversky (prospect theory),
Ariely (decoy effect), Schwartz (paradox of choice), Thaler (endowment effect).
Every principle carries its ethical use AND its dark side, so the agent knows
where persuasion stops and manipulation starts.
"""

TRAITS = [
    "price_sensitive",
    "time_poor",
    "risk_averse",
    "status_driven",
    "skeptical",
    "community_oriented",
    "novice",
]

STAGES = ["awareness", "consideration", "conversion", "retention"]

GOAL_TO_STAGE = {
    "awareness": "awareness",
    "leads": "consideration",
    "conversion": "conversion",
    "retention": "retention",
    "upsell": "retention",
}

PRINCIPLES = {
    "reciprocity": {
        "name": "Reciprocity",
        "origin": "Cialdini",
        "idea": "People want to give back after receiving real value first.",
        "stages": ["awareness", "consideration"],
        "boosts": ["skeptical", "price_sensitive", "novice"],
        "needs": [],
        "ethical_use": "Give something genuinely useful with no hidden catch.",
        "dark_side": "'Free' gifts that secretly lock people into paying.",
    },
    "commitment": {
        "name": "Commitment & Consistency",
        "origin": "Cialdini",
        "idea": "A small first yes makes the next, bigger yes feel natural.",
        "stages": ["consideration", "conversion"],
        "boosts": ["risk_averse", "novice", "time_poor"],
        "needs": [],
        "ethical_use": "Offer a tiny, easy first step that is useful on its own.",
        "dark_side": "Foot-in-the-door traps and hard-to-cancel trials.",
    },
    "social_proof": {
        "name": "Social Proof",
        "origin": "Cialdini",
        "idea": "When unsure, people copy what similar people do.",
        "stages": ["consideration", "conversion"],
        "boosts": ["risk_averse", "novice", "community_oriented"],
        "needs": ["facts"],
        "ethical_use": "Use real, verifiable numbers, reviews and case studies.",
        "dark_side": "Fake reviews, invented customer counts.",
    },
    "authority": {
        "name": "Authority",
        "origin": "Cialdini",
        "idea": "Credible expertise lowers perceived risk.",
        "stages": ["awareness", "consideration"],
        "boosts": ["skeptical", "risk_averse"],
        "needs": ["facts"],
        "ethical_use": "Show real credentials, certifications, years of experience.",
        "dark_side": "Fake experts, misleading 'as seen on' badges.",
    },
    "liking": {
        "name": "Liking",
        "origin": "Cialdini",
        "idea": "People buy from people they like and relate to.",
        "stages": ["awareness", "retention"],
        "boosts": ["community_oriented", "novice"],
        "needs": [],
        "ethical_use": "Be human: show the real team, story and shared values.",
        "dark_side": "Fake friendliness to lower someone's guard.",
    },
    "scarcity": {
        "name": "Scarcity",
        "origin": "Cialdini",
        "idea": "Limited things feel more valuable.",
        "stages": ["conversion"],
        "boosts": ["status_driven"],
        "needs": ["real_constraint"],
        "ethical_use": "Only mention limits that are true (real stock, real deadline).",
        "dark_side": "Fake countdown timers, 'only 2 left' lies.",
    },
    "unity": {
        "name": "Unity",
        "origin": "Cialdini (Pre-Suasion)",
        "idea": "Shared identity ('one of us') builds trust fast.",
        "stages": ["awareness", "retention"],
        "boosts": ["community_oriented", "status_driven"],
        "needs": [],
        "ethical_use": "Speak to a real community you actually belong to or serve.",
        "dark_side": "Us-vs-them messaging that excludes or divides.",
    },
    "loss_aversion": {
        "name": "Loss Aversion",
        "origin": "Kahneman & Tversky",
        "idea": "Losing something hurts about twice as much as gaining it feels good.",
        "stages": ["consideration", "conversion"],
        "boosts": ["risk_averse", "price_sensitive", "time_poor"],
        "needs": ["pain_point"],
        "ethical_use": "Name a real cost of the problem the customer already has.",
        "dark_side": "Inventing fears or exaggerating danger.",
    },
    "anchoring": {
        "name": "Anchoring",
        "origin": "Tversky & Kahneman",
        "idea": "The first number people see sets the reference for value.",
        "stages": ["conversion"],
        "boosts": ["price_sensitive", "skeptical"],
        "needs": ["price", "pain_point"],
        "ethical_use": "Compare price to a real alternative or the real cost of the problem.",
        "dark_side": "Fake 'was' prices that were never charged.",
    },
    "framing": {
        "name": "Price Framing",
        "origin": "Tversky & Kahneman",
        "idea": "The same price feels smaller when shown per day or per use.",
        "stages": ["conversion"],
        "boosts": ["price_sensitive"],
        "needs": ["price"],
        "ethical_use": "Break price into honest units; always show the full total too.",
        "dark_side": "Hiding the real total or recurring charges.",
    },
    "decoy": {
        "name": "Decoy Effect",
        "origin": "Ariely",
        "idea": "A third option makes the target option look like the obvious pick.",
        "stages": ["conversion", "retention"],
        "boosts": ["status_driven", "skeptical"],
        "needs": ["price"],
        "ethical_use": "Every tier must be a real, fair option someone could choose.",
        "dark_side": "Useless tiers built only to push people.",
    },
    "simplicity": {
        "name": "Choice Simplification",
        "origin": "Schwartz (Paradox of Choice)",
        "idea": "Too many options cause decision paralysis.",
        "stages": ["consideration", "conversion"],
        "boosts": ["time_poor", "novice"],
        "needs": [],
        "ethical_use": "Recommend one clear best option and say why.",
        "dark_side": "Hiding cheaper options people would prefer.",
    },
    "endowment": {
        "name": "Endowment Effect",
        "origin": "Thaler",
        "idea": "People value things more once they feel they own them.",
        "stages": ["conversion", "retention"],
        "boosts": ["risk_averse", "novice"],
        "needs": [],
        "ethical_use": "Let people try or personalise before buying; cancelling must be easy.",
        "dark_side": "Trials that silently convert to paid with hard cancellation.",
    },
}

# Industry profiles: default audience traits + principles to use carefully.
INDUSTRY_PROFILES = {
    "food_beverage": {"label": "Food & Beverage", "traits": ["community_oriented", "price_sensitive"], "caution": []},
    "retail_ecommerce": {"label": "Retail & E-commerce", "traits": ["price_sensitive", "time_poor"], "caution": []},
    "b2b_saas": {"label": "B2B Software / SaaS", "traits": ["skeptical", "time_poor", "risk_averse"], "caution": []},
    "real_estate": {"label": "Real Estate", "traits": ["risk_averse", "status_driven"], "caution": ["scarcity"]},
    "fitness_wellness": {"label": "Fitness & Wellness", "traits": ["novice", "community_oriented"], "caution": ["loss_aversion"]},
    "finance_insurance": {"label": "Finance & Insurance", "traits": ["risk_averse", "skeptical"], "caution": ["scarcity", "loss_aversion"]},
    "education": {"label": "Education & Training", "traits": ["novice", "price_sensitive"], "caution": []},
    "hospitality_travel": {"label": "Hospitality & Travel", "traits": ["status_driven", "time_poor"], "caution": []},
    "automotive": {"label": "Automotive", "traits": ["skeptical", "price_sensitive"], "caution": []},
    "professional_services": {"label": "Professional Services", "traits": ["skeptical", "risk_averse"], "caution": []},
    "other": {"label": "Other", "traits": [], "caution": []},
}

TRAIT_KEYWORDS = {
    "price_sensitive": ["student", "budget", "cheap", "afford", "young", "deal", "saving"],
    "time_poor": ["busy", "owner", "manager", "parent", "professional", "executive", "founder"],
    "risk_averse": ["first-time", "first time", "senior", "retire", "family", "careful"],
    "status_driven": ["luxury", "premium", "executive", "exclusive", "high-end"],
    "skeptical": ["engineer", "enterprise", "developer", "analyst", "cfo", "technical"],
    "community_oriented": ["local", "community", "neighbourhood", "neighborhood", "club", "cultural", "family"],
    "novice": ["beginner", "new to", "first", "student", "starting"],
}

TRAIT_OBJECTIONS = {
    "price_sensitive": "Is this worth the money compared to cheaper options?",
    "time_poor": "Will this take too much of my time to set up or use?",
    "risk_averse": "What if it doesn't work for me?",
    "status_driven": "Is this good enough for someone like me?",
    "skeptical": "Where is the proof this actually works?",
    "community_oriented": "Do people like me actually use this?",
    "novice": "Is this too complicated for a beginner?",
}

TRAIT_MOTIVATIONS = {
    "price_sensitive": "getting real value for every dollar",
    "time_poor": "saving time and mental energy",
    "risk_averse": "feeling safe about the decision",
    "status_driven": "quality and how it reflects on them",
    "skeptical": "evidence and clear logic",
    "community_oriented": "belonging and supporting people like them",
    "novice": "an easy, guided start",
}
