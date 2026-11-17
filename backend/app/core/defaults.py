"""Default values for every Admin-editable setting."""
from __future__ import annotations

from app.vision.profile import DEFAULT_SCAN_PROFILE

DEFAULTS: dict[str, dict] = {
    "upload_settings": {
        # MANUAL shows the Upload button. AUTO publishes as soon as a document is ready.
        "mode": "MANUAL",
        # When true a person must confirm every question before upload is possible.
        "require_confirmation": True,
    },
    "intake_rules": {
        "subject_regex": r"safe\s*dig",
        # The message body must match every pattern listed here.
        "body_required_regex": [],
        "allowed_sender_domains": [],
        "blocked_sender_domains": [],
        "blocked_keywords": ["lottery", "crypto", "wire transfer", "bitcoin", "you have won", "verify your account"],
        "allowed_extensions": ["pdf"],
        "max_attachment_mb": 60,
        "reject_failed_authentication": True,
        "use_llm_for_spam": True,
        "folder_name_regex": r"^(?P<order>\d{6,14})_(?P<name>.+)_(?P<user>[^_]+)$",
        "folder_stable_seconds": 10,
    },
    "classifier_rules": {
        "min_confidence": 0.6,
        # Wording only this document type contains. All phrases present settles the type,
        # whatever else the text mentions (LSBUD lists many other companies).
        "definitive": {"LSBUD": ["enquiry confirmation", "affected lsbud members"]},
        "filename": {
            "LSBUD": ["lsbud", "linesearch", "enquiry confirmation"],
            "GAS": ["gas", "cadent", "sgn", "wwu", "wales west", "ngn"],
            "ELECTRIC": ["electric", "electricity", "ukpn", "power network", "powergrid", "ssen", "nget", "enwl", "sp energy"],
            "WATER": ["water", "severn trent", "united utilities", "dwr cymru"],
        },
        "content": {
            "LSBUD": ["enquiry confirmation", "lsbud ref", "affected lsbud members"],
            "GAS": ["lp mains", "licensed gas transporter", "gas pipes owned", "low pressure mains", "plant protection"],
            "ELECTRIC": ["electricity networks", "power networks", "electric power distribution", "electricity transmission", "voltages (v)"],
            "WATER": ["water main", "clean water plan", "wastewater plan", "distribution mains", "trunk main", "water utilities", "ses water"],
        },
    },
    "validation_rules": {
        "min_classification_confidence": 0.6,
        "min_question_confidence": 0.7,
        "require_scheme_ref": True,
        "require_date_requested": True,
        "require_asset_owner": True,
        "max_plan_age_days": 28,
        "check_scheme_matches_order": True,
        "check_owner_in_lsbud": True,
        "require_map_page": True,
    },
    "ai_settings": {
        "enabled": False,
        "provider": "OPENAI_COMPATIBLE",
        "endpoint": "",
        "supports_images": True,
        "deployment": "gpt-4o",
        "api_version": "2024-02-15-preview",
        "max_tool_calls": 6,
        "max_vision_pages": 12,
        "min_vision_confidence": 0.6,
        "feedback_examples": 8,
    },
    "scan_profile": DEFAULT_SCAN_PROFILE,
}
