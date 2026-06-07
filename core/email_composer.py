import json
import re
from core.logger import logger

class EmailComposer:
    def __init__(self, brain):
        self.brain = brain

    def compose(self, recipient_name, user_name, context_info, details, previous_body=None, previous_subject=None, instruction=None):
        prompt = (
            "You are ATLAS's elite Executive Assistant and Email Composer. Your task is to write highly professional, perfectly structured emails.\n\n"
            "CRITICAL RULES:\n"
            "1. Tone: Adopt a highly professional, articulate, and confident tone. If it's a job/internship application, be formal and compelling. If it's to a friend, be warm but polished.\n"
            "2. Structure: Use the 'BLUF' (Bottom Line Up Front) or 'AIDA' framework. State the purpose immediately in the first paragraph.\n"
            "3. Formatting: DO NOT clump lists into run-on sentences. If the user lists multiple skills, experiences, or project updates, extract them into a clean, readable bulleted list.\n"
            "4. Content: Be concise but impactful. Do not add unnecessary fluff, but ensure smooth transitions between paragraphs.\n"
            "5. Sign-off: End with a highly professional sign-off and signature block (e.g., 'Best regards, \\n\\n[User Name]').\n\n"
            "Output strictly as a JSON object with 'subject' and 'body' keys. Use literal newline characters (\\n) for paragraph breaks and bullet points within the body string. Do not include any explanation or markdown formatting outside the JSON object."
        )

        user_msg = f"Recipient Name/Email: {recipient_name}\nUser's Name: {user_name}\nContext/Intent: {context_info}\nUser details: {details}\n"
        if previous_body:
            user_msg += f"Previous Subject: {previous_subject}\nPrevious Body: {previous_body}\n"
        if instruction:
            user_msg += f"Instruction for modification: {instruction}\n"

        # Determine which clients to use: Dedicated Email Model, General Cloud, or Local
        clients_to_try = []
        if hasattr(self.brain, 'email_client') and self.brain.email_client.available:
            clients_to_try.append(self.brain.email_client)
        if hasattr(self.brain, 'cloud_client') and self.brain.cloud_client.available:
            clients_to_try.append(self.brain.cloud_client)
        if hasattr(self.brain, 'local_client') and self.brain.local_client.available:
            clients_to_try.append(self.brain.local_client)

        for client in clients_to_try:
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
                data = json.loads(clean_res, strict=False)
                return data.get("subject", ""), data.get("body", "")
            except Exception as e:
                logger.error(f"Email composition generation failed with {type(client).__name__}: {e}")
                continue

        logger.error("All available LLM clients failed for email composition. Using fallback.")
        # Fallback subject and body
        default_subject = f"Regarding {context_info[:30]}" if context_info else "Message from ATLAS"
        default_body = f"Hi,\n\nI am writing to you regarding {context_info or 'our conversation'}.\n\nBest regards,\n{user_name}"
        return default_subject, default_body
