import os
from collections import deque
from pathlib import Path

import yaml
from dotenv import load_dotenv

load_dotenv()

from core.logger import logger


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = ROOT / "config" / "settings.yaml"
SYSTEM_PROMPT = (
    "You are ATLAS, an advanced AI assistant. "
    "You are concise, helpful, and respond in a natural speaking tone. "
    "Keep responses brief and conversational since they will be spoken aloud. "
    "Never use markdown or bullet points in your responses. "
    "If the user asks about something you don't know, say so honestly. "
    "When given memory context, use it naturally without mentioning the retrieval process."
)


class GroqClient:
    def __init__(self, api_key=None, model="llama-3.1-8b-instant", max_history=10):
        self.api_key = api_key
        self.model = model
        self.max_history = max_history
        self._history = deque(maxlen=max_history * 2)
        self._available = None

    @property
    def available(self): 
        if self._available is None:
            self._check()
        return self._available

    def _check(self):
        if not self.api_key:
            self._available = False
            return
        try:
            from groq import Groq
            client = Groq(api_key=self.api_key)
            client.models.list()
            self._available = True
        except Exception:
            self._available = False

    def generate(self, system_prompt, user_message, memory_context=""):
        if not self.available:
            raise RuntimeError("Groq client unavailable")

        from groq import Groq
        client = Groq(api_key=self.api_key)

        messages = [{"role": "system", "content": system_prompt}]
        if memory_context:
            messages.append({
                "role": "system",
                "content": f"Relevant memory context:\n{memory_context}",
            })
        for entry in list(self._history):
            messages.append(entry)
        messages.append({"role": "user", "content": user_message})

        completion = client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0.7,
            max_tokens=256,
        )
        response = completion.choices[0].message.content.strip()

        self._history.append({"role": "user", "content": user_message})
        self._history.append({"role": "assistant", "content": response})

        return response


class OllamaBrainClient:
    def __init__(self, host="http://127.0.0.1:11434", model="qwen2.5"):
        self.host = host.rstrip("/")
        self.model = model
        self._history = deque(maxlen=20)
        self._available = None

    @property
    def available(self):
        if self._available is None:
            self._check()
        return self._available

    def _check(self):
        try:
            import requests
            r = requests.get(f"{self.host}/api/tags", timeout=3)
            self._available = r.status_code == 200
        except Exception:
            self._available = False

    def generate(self, system_prompt, user_message, memory_context=""):
        if not self.available:
            raise RuntimeError("Ollama client unavailable")

        import requests

        messages = [{"role": "system", "content": system_prompt}]
        if memory_context:
            messages.append({
                "role": "system",
                "content": f"Relevant memory context:\n{memory_context}",
            })
        for entry in list(self._history):
            messages.append(entry)
            
        if self._history:
            messages.append({
                "role": "system",
                "content": f"CRITICAL REMINDER OF YOUR PERSONA:\n{system_prompt}"
            })
            
        messages.append({"role": "user", "content": user_message})

        r = requests.post(
            f"{self.host}/api/chat",
            json={
                "model": self.model,
                "messages": messages,
                "stream": False,
                "options": {"temperature": 0.7, "num_predict": 256},
            },
            timeout=30,
        )
        r.raise_for_status()
        response = r.json()["message"]["content"].strip()

        self._history.append({"role": "user", "content": user_message})
        self._history.append({"role": "assistant", "content": response})

        return response


class GoogleAIStudioClient:
    def __init__(self, api_key=None, model="gemma-4-26b-a4b-it"):
        self.api_key = api_key
        self.model = model
        self._available = None
        self._client = None

    @property
    def available(self):
        if self._available is None:
            self._check()
        return self._available

    def _check(self):
        if not self.api_key:
            self._available = False
            return
        try:
            from google import genai
            self._client = genai.Client(api_key=self.api_key)
            self._available = True
        except Exception:
            self._available = False

    def generate(self, system_prompt, user_message, memory_context=""):
        if not self.available:
            raise RuntimeError("Google AI Studio client unavailable")

        from core.logger import logger
        from google.genai import types

        sys_text = system_prompt
        if memory_context:
            sys_text += f"\n\nRelevant memory context:\n{memory_context}"

        try:
            response = self._client.models.generate_content(
                model=self.model,
                contents=user_message,
                config=types.GenerateContentConfig(
                    system_instruction=sys_text,
                    temperature=0.7,
                    max_output_tokens=512,
                ),
            )
            
            # Extract only non-thought text parts from the response
            if response.candidates:
                candidate = response.candidates[0]
                finish_reason = str(candidate.finish_reason) if candidate.finish_reason else 'Unknown'
                
                if candidate.content and candidate.content.parts:
                    # Filter out thought parts, keep only actual text
                    text_parts = []
                    for p in candidate.content.parts:
                        if hasattr(p, 'thought') and p.thought:
                            continue  # Skip thinking parts
                        if hasattr(p, 'text') and p.text:
                            text_parts.append(p.text)
                    
                    result = "".join(text_parts).strip()
                    if result:
                        if "MAX_TOKENS" in finish_reason:
                            logger.warning(f"Google AI Studio partial response (finish_reason={finish_reason}), using partial text.")
                        return result
                
                logger.warning(f"Google AI Studio returned no text. Finish reason: {finish_reason}")
            else:
                logger.warning("Google AI Studio returned no candidates.")
            
            return "I couldn't generate a summary due to an API restriction or safety filter."
        except Exception as e:
            logger.error(f"Google AI Studio error: {e}")
            raise


class Brain:
    def __init__(self, config_path=None):
        if config_path is None:
            config_path = DEFAULT_CONFIG_PATH
        if isinstance(config_path, (str, Path)):
            with open(config_path, "r") as f:
                self.config = yaml.safe_load(f)
        else:
            self.config = config_path

        groq_cfg = self.config.get("groq", {})
        ollama_cfg = self.config.get("ollama", {})
        gai_cfg = self.config.get("google_ai_studio", {})

        groq_api_key = os.environ.get("GROQ_API_KEY") or groq_cfg.get("api_key", "")
        self.cloud_client = GroqClient(
            api_key=groq_api_key,
            model=groq_cfg.get("chat_model", "llama-3.3-70b-versatile"),
            max_history=groq_cfg.get("max_history_turns", 10),
        )
        self.email_client = GroqClient(
            api_key=groq_api_key,
            model=groq_cfg.get("email_model", "meta-llama/llama-4-scout-17b-16e-instruct"),
            max_history=1,
        )
        self.local_client = OllamaBrainClient(
            host=ollama_cfg.get("host", "http://127.0.0.1:11434"),
            model=ollama_cfg.get("brain_model", "liquidai/lfm2.5-1.2b-instruct"),
        )
        gai_api_key = os.environ.get("GOOGLE_API_KEY") or gai_cfg.get("api_key", "")
        self.gemma_client = GoogleAIStudioClient(
            api_key=gai_api_key,
            model=gai_cfg.get("model", "gemini-3.1-flash-lite")
        )

        self._system_prompt = SYSTEM_PROMPT
        self._warmed_up = False

        cloud_status = "available" if self.cloud_client.available else "no key / unavailable"
        local_status = "available" if self.local_client.available else "unavailable"
        logger.info(
            f"Brain initialized: cloud={self.cloud_client.model} ({cloud_status}), "
            f"local={self.local_client.model} ({local_status})"
        )

    def set_system_prompt(self, prompt):
        self._system_prompt = prompt
        logger.info("Brain system prompt updated")

    def generate_response(self, text, route=None, memory_context=None):
        text = text.strip()
        if not text:
            return "I didn't catch that. Could you repeat?"

        use_cloud = self._should_use_cloud(route)
        memory_str = memory_context if memory_context else ""

        if use_cloud and self.cloud_client.available:
            try:
                logger.debug(f"Using cloud LLM (route={route})")
                return self.cloud_client.generate(
                    self._system_prompt, text, memory_str
                )
            except Exception as e:
                logger.warning(f"Cloud LLM failed, falling back to local: {e}")

        if self.local_client.available:
            try:
                local_prompt = self._system_prompt
                if route == "route_local_tool":
                    local_prompt += (
                        "\n\nYou may respond with 'TOOL: tool_name' if the request "
                        "requires executing a local tool or automation. "
                        "Available tools: youtube_play, browser_search, "
                        "gmail_agent, desktop_control, spotify_like, "
                        "spotify_unlike, spotify_save_album, "
                        "web_search, define, news_aggregator, "
                        "media_control, volume_control."
                    )
                logger.debug(f"Using local LLM (route={route})")
                return self.local_client.generate(
                    local_prompt, text, memory_str
                )
            except Exception as e:
                logger.error(f"Local LLM also failed: {e}")

        return "I'm having trouble connecting to my language models right now."

    def set_system_prompt(self, prompt):
        """Update the active system prompt (called by PersonaManager on switch)."""
        if prompt and prompt.strip():
            self._system_prompt = prompt
            logger.info(f"System prompt updated ({len(prompt)} chars)")

    def naturalize(self, text):
        if not text or text.endswith("?") or len(text) < 45:
            return text
        try:
            prompt = (
                f"Rephrase the following text to sound natural when spoken aloud. "
                f"Keep it concise and conversational, but strictly preserve all specific times, dates, and numbers. Do not add information.\n\n"
                f"Text: {text}\n\nRephrased:"
            )
            if self.cloud_client.available:
                sys_prompt = "You are ATLAS, an advanced AI rephrasing text for speech."
                return self.cloud_client.generate(sys_prompt, prompt)
            elif self.local_client.available:
                sys_prompt = f"{getattr(self, '_system_prompt', '')}\n\nYou are rephrasing text for speech."
                return self.local_client.generate(sys_prompt, prompt)
            return text
        except Exception:
            return text

    def warmup(self):
        if self._warmed_up:
            return
        logger.info("Warming up brain models...")
        if self.local_client.available:
            try:
                self.local_client.generate(
                    self._system_prompt,
                    "Warmup ping. Reply with exactly one word: Ready.",
                )
                logger.info("Local brain warmed up")
            except Exception as e:
                logger.warning(f"Local brain warmup failed: {e}")
        if self.cloud_client.available:
            try:
                self.cloud_client.generate(
                    self._system_prompt,
                    "Warmup ping. Reply with exactly one word: Ready.",
                )
                logger.info("Cloud brain warmed up")
            except Exception as e:
                logger.warning(f"Cloud brain warmup failed: {e}")
        
        # Clear the warmup pings from history so they don't confuse the LLM
        self.clear_history()
        self._warmed_up = True

    def clear_history(self):
        self.cloud_client._history.clear()
        self.local_client._history.clear()
        logger.info("Conversation history cleared")

    @staticmethod
    def _should_use_cloud(route):
        if route is None:
            return False
        route_lower = str(route).lower()
        cloud_routes = {
            "route_cloud_complex",
            "general_chat",
            "browser_search",
            "browser_open_url",
            "browser_extract",
            "clarification",
        }
        return route_lower in cloud_routes

    @property
    def stats(self):
        return {
            "cloud_available": self.cloud_client.available,
            "cloud_model": self.cloud_client.model,
            "local_available": self.local_client.available,
            "local_model": self.local_client.model,
            "cloud_history": len(self.cloud_client._history),
            "local_history": len(self.local_client._history),
            "warmed_up": self._warmed_up,
        }
