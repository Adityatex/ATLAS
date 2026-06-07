import json
import re
from core.logger import logger

class EmailComposer:
    def __init__(self, brain):
        self.brain = brain

    def compose(self, recipient_name, user_name, context_info, details, previous_body=None, previous_subject=None, instruction=None):
        prompt = (
            "You are ATLAS's Email Composer. Write a professional, context-aware email.\n\n"
            "Rules:\n"
            "- Infer the appropriate tone from the user's intent (formal for job applications, casual for friends).\n"
            "- Use the recipient's name if known; otherwise use appropriate salutation.\n"
            "- Include a clear subject line.\n"
            "- Keep body concise but complete. Do not add fluff.\n"
            "- If the user provided skills/experience, weave them naturally into the narrative.\n"
            "- End with a professional sign-off using the user's configured name.\n\n"
            "Output strictly as a JSON object with 'subject' and 'body' keys. Do not include any explanation or markdown formatting outside the JSON object."
        )

        user_msg = f"Recipient Name/Email: {recipient_name}\nUser's Name: {user_name}\nContext/Intent: {context_info}\nUser details: {details}\n"
        if previous_body:
            user_msg += f"Previous Subject: {previous_subject}\nPrevious Body: {previous_body}\n"
        if instruction:
            user_msg += f"Instruction for modification: {instruction}\n"

        # Determine which client to use: Gemma, Groq (cloud), or local
        client = None
        if hasattr(self.brain, 'gemma_client') and self.brain.gemma_client.available:
            client = self.brain.gemma_client
        elif hasattr(self.brain, 'cloud_client') and self.brain.cloud_client.available:
            client = self.brain.cloud_client
        else:
            client = self.brain.local_client

        try:
            logger.info(f"Composing email using {type(client).__name__}...")
            response = client.generate(prompt, user_msg)
            logger.info(f"Composer response: {response}")

            # Safe JSON extraction
            clean_res = response.strip()
            if clean_res.startswith("```"):
                clean_res = re.sub(r"^```(?:json)?", "", clean_res).strip()
                clean_res = re.sub(r"```$", "", clean_res).strip()

            # Attempt parsing
            data = json.loads(clean_res)
            return data.get("subject", ""), data.get("body", "")
        except Exception as e:
            logger.error(f"Email composition generation failed: {e}")
            # Fallback subject and body
            default_subject = f"Regarding {context_info[:30]}" if context_info else "Message from ATLAS"
            default_body = f"Hi,\n\nI am writing to you regarding {context_info or 'our conversation'}.\n\nBest regards,\n{user_name}"
            return default_subject, default_body
