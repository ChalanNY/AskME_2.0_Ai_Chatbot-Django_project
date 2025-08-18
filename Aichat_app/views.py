import uuid
import os
import logging

from django.shortcuts import render
from django.views.decorators.http import require_http_methods
from django.utils import timezone
from django.conf import settings

import google.generativeai as genai
from dotenv import load_dotenv
import markdown
import bleach

from .models import ChatSession, ChatMessage


load_dotenv()

API_KEY = os.getenv("GEMINI_API_KEY")

if API_KEY:
    genai.configure(api_key=API_KEY)

    model = genai.GenerativeModel(model_name="models/gemini-1.5-flash")
else:
    model = None


MAX_CONTEXT_MESSAGES = 100


ALLOWED_TAGS = [
    "p", "br", "strong", "em", "ul", "ol", "li", "code", "pre",
    "a", "blockquote", "h1", "h2", "h3"
]
ALLOWED_ATTRS = {
    "a": ["href", "title", "rel", "target"]
}

logger = logging.getLogger(__name__)



def get_or_create_chat_session(request):
    """
    1) Check if browser session already has 'chat_session_id'.
    2) If yes, try to load ChatSession from DB.
    3) If missing or not present, create a new ChatSession row and store id in request.session.
    This follows our previous plan to keep session meta in one model and messages in another.
    """
    session_key = request.session.get("chat_session_id")
    if session_key:
        session = ChatSession.objects.filter(session_id=session_key).first()
        if session:
            return session

    new_session_id = uuid.uuid4().hex
    session = ChatSession.objects.create(session_id=new_session_id)
    request.session["chat_session_id"] = new_session_id
    return session



@require_http_methods(["GET", "POST"])
def askme_chat(request):
    """
    Workflow (matches our discussion):
    - Ensure a ChatSession exists for this browser.
    - On POST:
        * Save user prompt as ChatMessage(role='user')
        * Collect recent history (last N messages) and format it for Gemini
        * Call Gemini to generate assistant reply
        * Save assistant reply as ChatMessage(role='assistant')
    - Finally: fetch whole session message history and pass to template as a dictionary/list
    """
    session = get_or_create_chat_session(request)

    if model is None:
        messages_qs = ChatMessage.objects.filter(session=session).order_by("timestamp")
        messages_to_render = _prepare_messages_for_render(messages_qs)
        context = {
            "messages": messages_to_render,
            "error": "Gemini API key not configured. Set GEMINI_API_KEY in your environment."
        }
        return render(request, "chat_ui.html", context)


    if request.method == "POST":
        user_text = (request.POST.get("question") or "").strip()

        if user_text:

            try:
                ChatMessage.objects.create(session=session, role="user", content=user_text)
            except Exception as e:
                logger.exception("Failed to save user message: %s", e)


            history_qs = ChatMessage.objects.filter(session=session).order_by("timestamp")
            recent_messages = list(history_qs)[-MAX_CONTEXT_MESSAGES:]

            conversation_lines = []
            for msg in recent_messages:
                role_label = "User:" if msg.role == "user" else "Assistant:"
                conversation_lines.append(f"{role_label} {msg.content}")
            conversation_text = "\n".join(conversation_lines)

            assistant_raw_text = ""
            try:
                gen_response = model.generate_content(conversation_text)
                assistant_raw_text = getattr(gen_response, "text", str(gen_response))
            except Exception as e:
                logger.exception("Gemini API call failed: %s", e)
                assistant_raw_text = f"[Error generating AI response: {str(e)}]"

            try:
                ChatMessage.objects.create(session=session, role="assistant", content=assistant_raw_text)
            except Exception as e:
                logger.exception("Failed to save assistant message: %s", e)

    messages_qs = ChatMessage.objects.filter(session=session).order_by("timestamp")
    messages_to_render = _prepare_messages_for_render(messages_qs)

    context = {
        "messages": messages_to_render,
        "session_id": session.session_id,
    }

    return render(request, "chat_ui.html", context)

def _prepare_messages_for_render(messages_qs):
    """
    Convert ChatMessage queryset into a list of dicts:
        [{'role': 'user', 'content': 'plain text'}, {'role': 'assistant', 'content': '<safe html>'}, ...]
    Notes:
    - Assistant messages are converted from markdown -> HTML then sanitized with bleach.
    - User messages are kept as plain text (template will autoescape them).
    This implements our rule: "backend generates only the new response; template renders the full history".
    """
    rendered = []
    for m in messages_qs:
        if m.role == "assistant":
            # Convert markdown -> HTML (AI often returns markdown)
            try:
                html = markdown.markdown(m.content or "")
            except Exception:
                # fallback: treat as plain text if markdown conversion fails
                html = "<p>" + (m.content or "") + "</p>"

            safe_html = bleach.clean(html, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRS)
            rendered.append({"role": "assistant", "content": safe_html})
        else:
            rendered.append({"role": "user", "content": m.content or ""})
    return rendered
