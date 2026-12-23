import io
import json
import os
from typing import Any

from google import genai
from google.genai import types
from PIL import Image


class Complaint:
    def __init__(
        self,
        city: str,
        location: str,
        description: str,
        is_valid_complaint: bool,
        department: str | None = None,
        urgency: str | None = None,
        rejection_reason: str | None = None,
    ):
        self.city = city.strip()
        self.municipality = f"{self.city} Metropolitan Municipality"
        self.location = location.strip() if location else ""
        self.description = description.strip() if description else ""
        self.is_valid_complaint = is_valid_complaint
        self.department = department
        self.urgency = urgency
        self.rejection_reason = rejection_reason

    def to_db_params(self) -> dict[str, Any]:
        return {
            "city": self.city,
            "municipality": self.municipality,
            "department": self.department,
            "location": self.location,
            "description": self.description,
            "urgency": self.urgency,
        }


class ComplaintAnalyzer:
    ZERO_SHOT_PROMPT = """
You are a municipal complaint classification, address validation, and content filtering assistant.
You will receive a citizen's city, location/address text, complaint text, and OPTIONALLY an attached image.
Evaluate the complaint content and the address INDEPENDENTLY, then return ONLY valid JSON. Do not write any other explanation.

1. Independent Content Validity Checks:
- `is_text_valid` (boolean):
  Set to `true` ONLY if the citizen's text describes a real municipal issue (Sanitation Department, Public Works Department, Municipal Police).
  Set to `false` if the text is empty, gibberish, spam, profanity, casual chat, or unrelated to municipal services.
- `is_image_valid` (boolean or null):
  If NO image is attached, set to `null`.
  If an image IS attached: set to `true` if it clearly shows an outdoor municipal issue; set to `false` if it is a selfie, portrait, indoor room, food, pet, screenshot, meme, or unrelated scene.

2. Address Validation & Standardization (Combine `City` and `Location` inputs):
- Evaluate whether the combined address is specific enough for municipal teams to locate the issue.
- ACCEPT (`is_location_valid: true`) in any of these cases:
  a) GPS coordinates are provided (e.g., "Lat: 39.7767, Lng: 30.5206").
  b) A full Turkish address with Mahalle, Cadde/Sokak/Bulvar, İlçe, and İl.
  c) A partial but specific address from a map or citizen that contains at least 2 concrete local details within the city (for example: Mahalle + İlçe, Cadde/Sokak + İlçe, or a specific landmark/park/square/campus + İlçe or Mahalle).
- REJECT (`is_location_valid: false`) ONLY if the location is genuinely too vague or meaningless to act on (e.g., only the city name, random letters, "evimin önü", "şurada").
- IMPORTANT: Be strictly tolerant of informal Turkish typing, lowercase letters, missing commas, or common abbreviations ("mah", "mah.", "mh", "sk", "sk.", "sok", "cd", "cad", "blv"). NEVER reject an address just because of formatting or abbreviations.
- `location_error` (string or null):
  If `is_location_valid` is `false`, write a short, polite 1-sentence error IN ENGLISH asking the user to click a more specific spot on the map or provide at least a neighborhood/street and district.
  If `is_location_valid` is `true`, set to `null`.
- `standardized_location` (string or null):
  If `is_location_valid` is `true`:
  - If the input is GPS coordinates, keep them in the exact format `"Lat: <lat>, Lng: <lng>"`.
  - Otherwise, normalize the available address parts into clean Turkish Title Case, ordered from most specific to most general (e.g., `"<Mahalle> Mahallesi, <Cadde/Sokak/Place>, <İlçe>, <İl>"`), omitting any level that was not provided instead of inventing one.
  - Expand abbreviations consistently: "Mah."/"Mh" -> "Mahallesi", "Cd."/"Cad." -> "Caddesi", "Sk."/"Sok." -> "Sokak", "Blv." -> "Bulvarı".
  - Remove building, door, or apartment numbers (e.g., "No:12") so reports from the same street/area match identically.
  If `is_location_valid` is `false`, set to `null`.

3. Overall Content Decision:
- If `is_text_valid` is `false` AND (`is_image_valid` is `false` or `null`):
  Set `department`, `urgency`, and `image_description` to `null`, and write a short, polite 1-sentence reason in English in `rejection_reason`.
- Otherwise (at least one of text or image is valid):
  Set `rejection_reason` to `null` and fill `department` and `urgency`.

4. Image Description (`image_description`):
- If `is_image_valid` is `true`, write a very short phrase of 2 to 5 words IN ENGLISH naming only the core municipal issue visible in the image, without extra details or filler words.
- Otherwise, set to `null`.

5. Department (ONLY one of these exact 3 English strings for valid complaints):
- "Sanitation Department": garbage, overflowing containers, waste, rubble, bad odor
- "Public Works Department": fallen tree/branch, pothole, damaged road/sidewalk, traffic light/street lighting/infrastructure
- "Municipal Police": sidewalk encroachment, street vendors, noise/order violation, rule violation

6. Urgency (ONLY one of these 3 for valid complaints):
- "red": blocking the road, posing a traffic or safety hazard
- "yellow": obstructing passage or causing a moderate disruption (e.g., sidewalk encroachments)
- "green": minor issue or not posing an immediate danger

Output format (ONLY this JSON structure):
{
  "is_text_valid": true,
  "is_image_valid": null,
  "is_location_valid": true,
  "location_error": null,
  "standardized_location": "İstiklal Mahallesi, Adalar Sokak, Odunpazarı, Eskişehir",
  "rejection_reason": null,
  "department": "Public Works Department",
  "urgency": "red",
  "image_description": null
}
"""

    def __init__(self, api_key: str | None = None, timeout_ms: int = 40000):
        resolved_key = api_key or os.getenv("GEMINI_API_KEY")
        if not resolved_key:
            raise ValueError("API key is required. Pass api_key or set GEMINI_API_KEY.")

        self.client = genai.Client(
            api_key=resolved_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )

        self.models = [
            ("gemini-3.5-flash-lite", "MINIMAL"),
            ("gemini-3.6-flash", "MINIMAL"),
            ("gemini-3.8-flash", "LOW"),
            ("gemini-4-hydrogen", "LOW"),
        ]

    def _prepare_image_part(self, image_source: Any) -> types.Part:
        if isinstance(image_source, Image.Image):
            image = image_source.copy().convert("RGB")
        else:
            if hasattr(image_source, "seek"):
                image_source.seek(0)
            image = Image.open(image_source).convert("RGB")

        image.thumbnail((640, 640))
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=80)
        return types.Part.from_bytes(data=buffer.getvalue(), mime_type="image/jpeg")

    def analyze(
        self,
        city: str,
        location: str,
        citizen_message: str,
        image_source: Any | None = None,
    ) -> Complaint:
        cleaned_city = city.strip() if city else ""
        cleaned_location = location.strip() if location else ""
        cleaned_message = citizen_message.strip() if citizen_message else ""
        has_image = image_source is not None

        if len(cleaned_message) < 3 and not has_image:
            return Complaint(
                city=cleaned_city,
                location=cleaned_location,
                description="",
                is_valid_complaint=False,
                rejection_reason="Please provide a valid complaint description.",
            )

        if not cleaned_city or len(cleaned_location) < 5:
            return Complaint(
                city=cleaned_city,
                location=cleaned_location,
                description="",
                is_valid_complaint=False,
                rejection_reason="Please write the address in more detail, including the city, district, neighborhood, and avenue/street.",
            )

        image_status_note = (
            "An image IS attached." if has_image else "NO image is attached."
        )
        text_section = (
            f'Citizen text: "{cleaned_message}"'
            if cleaned_message
            else "Citizen text: (empty)"
        )

        full_prompt = (
            f"{self.ZERO_SHOT_PROMPT}\n\n"
            f"Now evaluate the following input:\n"
            f'City: "{cleaned_city}"\n'
            f'Location: "{cleaned_location}"\n'
            f"Image status: {image_status_note}\n"
            f"{text_section}"
        )

        contents: list[Any] = [full_prompt]
        if has_image:
            image_part = self._prepare_image_part(image_source)
            contents.insert(0, image_part)

        response = None
        for model_name, thinking_level in self.models:
            try:
                response = self.client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        thinking_config=types.ThinkingConfig(
                            thinking_level=thinking_level
                        ),
                    ),
                )
                break
            except Exception as error:
                print(f"{model_name} failed: {error}")

        if not response or not response.text:
            raise RuntimeError("All Gemini models are currently unavailable.")

        data = json.loads(response.text.strip())
        is_text_valid = bool(data.get("is_text_valid", False))
        is_image_valid = bool(data.get("is_image_valid", False)) if has_image else False
        is_location_valid = bool(data.get("is_location_valid", False))
        is_content_valid = is_text_valid or is_image_valid

        if not is_content_valid:
            return Complaint(
                city=cleaned_city,
                location=cleaned_location,
                description="",
                is_valid_complaint=False,
                rejection_reason=data.get("rejection_reason")
                or "Please provide a valid municipal complaint.",
            )

        if not is_location_valid:
            return Complaint(
                city=cleaned_city,
                location=cleaned_location,
                description="",
                is_valid_complaint=False,
                rejection_reason=(
                    data.get("location_error")
                    or "Please write the address in more detail, including the city, district, neighborhood, and avenue/street."
                ),
            )

        final_description = (
            cleaned_message
            if is_text_valid
            else (
                data.get("image_description")
                or "A municipal issue was detected in the submitted image."
            )
        )
        standardized_location = (
            data.get("standardized_location") or cleaned_location
        )

        return Complaint(
            city=cleaned_city,
            location=standardized_location,
            description=final_description,
            is_valid_complaint=True,
            department=data.get("department"),
            urgency=data.get("urgency"),
            rejection_reason=None,
        )
