"""
AI Support Ticket System — Unified Streamlit Frontend
======================================================
A single-file app with sidebar navigation between:
  - 💬 User Chat   — select a category, chat with the AI, get a ticket
  - 🔧 Admin Panel — manage categories and their required questions
"""

import json
import time
import requests
import streamlit as st

# ── Configuration ──────────────────────────────────────────────────────────────
API_BASE = "http://localhost:8000"
LLM_TIMEOUT = 180   # seconds — local LLM inference can be slow on CPU
API_TIMEOUT = 8


# ════════════════════════════════════════════════════════════════════════════════
#  Page config & global CSS
# ════════════════════════════════════════════════════════════════════════════════

st.set_page_config(
    page_title="AI Support Tickets",
    page_icon="🎫",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
/* ── Global font & colours ────────────────────────────────────────── */
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

/* ── Sidebar ─────────────────────────────────────────────────────── */
[data-testid="stSidebar"] {
    background: linear-gradient(160deg, #0f172a 0%, #1e293b 100%);
    border-right: 1px solid #334155;
}
[data-testid="stSidebar"] * { color: #e2e8f0 !important; }
[data-testid="stSidebar"] .stRadio label {
    font-size: 1.05rem;
    padding: 6px 0;
    cursor: pointer;
}

/* ── Chat messages ───────────────────────────────────────────────── */
[data-testid="stChatMessage"] {
    border-radius: 12px;
    margin-bottom: 6px;
    padding: 2px 8px;
}

/* ── Ticket summary card ─────────────────────────────────────────── */
.ticket-card {
    background: linear-gradient(135deg, #0f2027, #203a43, #2c5364);
    border: 1px solid #38bdf8;
    border-radius: 14px;
    padding: 24px 28px;
    margin-top: 16px;
    color: #f1f5f9;
}
.ticket-card h2 { color: #38bdf8; margin-bottom: 12px; font-size: 1.3rem; }
.ticket-row { display: flex; gap: 12px; margin: 8px 0; }
.ticket-label {
    color: #94a3b8;
    font-weight: 600;
    min-width: 220px;
    flex-shrink: 0;
}
.ticket-value { color: #e2e8f0; }

/* ── Progress bar label ──────────────────────────────────────────── */
.progress-label {
    font-size: 0.82rem;
    color: #64748b;
    margin-bottom: 4px;
}

/* ── Primary button override ────────────────────────────────────── */
div[data-testid="stButton"] > button[kind="primary"] {
    background: linear-gradient(90deg, #0ea5e9, #6366f1);
    border: none;
    color: white;
    font-weight: 600;
    border-radius: 8px;
    padding: 8px 20px;
    transition: opacity .2s;
}
div[data-testid="stButton"] > button[kind="primary"]:hover { opacity: 0.88; }
</style>
""", unsafe_allow_html=True)


# ════════════════════════════════════════════════════════════════════════════════
#  API helpers (shared)
# ════════════════════════════════════════════════════════════════════════════════

def _get(path: str, timeout: int = API_TIMEOUT):
    return requests.get(f"{API_BASE}{path}", timeout=timeout)

def _post(path: str, payload: dict, timeout: int = API_TIMEOUT):
    return requests.post(f"{API_BASE}{path}", json=payload, timeout=timeout)

def _delete(path: str, timeout: int = API_TIMEOUT):
    return requests.delete(f"{API_BASE}{path}", timeout=timeout)

def api_fetch_categories() -> list[dict]:
    try:
        r = _get("/api/categories")
        r.raise_for_status()
        return r.json()
    except requests.exceptions.ConnectionError:
        st.error("⚠️ Cannot reach the backend. Is the FastAPI server running on port 8000?")
        return []
    except Exception as e:
        st.error(f"Failed to load categories: {e}")
        return []

def api_fetch_session_status(session_id: int) -> dict | None:
    try:
        r = _get(f"/api/chat/session/{session_id}")
        r.raise_for_status()
        return r.json()
    except Exception:
        return None

def api_fetch_ticket(ticket_id: int) -> dict | None:
    try:
        r = _get(f"/api/tickets/{ticket_id}")
        r.raise_for_status()
        return r.json()
    except Exception:
        return None


# ════════════════════════════════════════════════════════════════════════════════
#  Sidebar navigation
# ════════════════════════════════════════════════════════════════════════════════

with st.sidebar:
    st.markdown("## 🎫 Support Tickets")
    st.markdown("*AI-Powered Helpdesk*")
    st.markdown("---")

    nav = st.radio(
        "Navigation",
        ["💬 User Chat", "🔧 Admin Panel"],
        label_visibility="collapsed",
    )
    st.markdown("---")
    st.caption("Powered by Qwen 0.8B · FastAPI · SQLite")


# ════════════════════════════════════════════════════════════════════════════════
#  USER CHAT
# ════════════════════════════════════════════════════════════════════════════════

def render_ticket_summary(ticket_id: int, category_name: str, answers: dict, summary_text: str | None = None):
    """Render the completed ticket as a styled summary card."""
    summary_html = f'<div style="margin: 16px 0; padding: 14px; background: rgba(56, 189, 248, 0.1); border-left: 4px solid #38bdf8; border-radius: 6px;"><strong style="color: #38bdf8; font-size: 1.1rem;">📝 Destek Özeti</strong><br><br><span style="line-height: 1.5; color: #e2e8f0;">{summary_text}</span></div>' if summary_text else ""
    
    st.markdown(f"""
<div class="ticket-card">
  <h2>🎟️ Ticket #{ticket_id} Created</h2>
  <p style="color:#94a3b8;margin-bottom:16px;">Category: <strong style="color:#e2e8f0">{category_name}</strong></p>
  {summary_html}
  {''.join(f'<div class="ticket-row"><span class="ticket-label">{q}</span><span class="ticket-value">{a}</span></div>' for q, a in answers.items())}
</div>
""", unsafe_allow_html=True)


def init_chat_state():
    defaults = {
        "chat_session_id": None,
        "chat_messages": [],          # list of (role, content)
        "chat_completed": False,
        "chat_ticket_id": None,
        "chat_category": None,        # full subcategory dict
        "chat_parent_id": None,      # selected main category ID
        "chat_answered_count": 0,
        "chat_total_questions": 0,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def reset_chat():
    keys = ["chat_session_id", "chat_messages", "chat_completed",
            "chat_ticket_id", "chat_category", "chat_parent_id", "chat_answered_count", "chat_total_questions"]
    for k in keys:
        if k in st.session_state:
            del st.session_state[k]
    init_chat_state()


def render_user_chat():
    init_chat_state()

    st.title("💬 New Support Ticket")
    st.markdown("Chat with our AI assistant. Select a category to begin.")

    # ── Step 1: Category selection (Main -> Sub) ──────────────────────────────
    if not st.session_state["chat_session_id"]:
        # Fetch all categories once or filter by parent
        all_categories = api_fetch_categories()
        if not all_categories:
            st.info("No categories are configured yet.", icon="⚠️")
            return

        main_categories = [c for c in all_categories if c.get("parent_id") is None]
        
        # Step 1: Main Category
        if st.session_state["chat_parent_id"] is None:
            st.markdown("### Step 1 — Choose a department")
            cols = st.columns(min(len(main_categories), 4))
            for i, cat in enumerate(main_categories):
                with cols[i % 4]:
                    with st.container(border=True):
                        st.markdown(f"### {cat['name']}")
                        if cat.get("description"):
                            st.caption(cat["description"])
                        if st.button("Open →", key=f"main_{cat['id']}", use_container_width=True, type="primary"):
                            st.session_state["chat_parent_id"] = cat["id"]
                            st.rerun()
            return

        # Step 2: Subcategory
        parent_id = st.session_state["chat_parent_id"]
        parent_cat = next((c for c in main_categories if c["id"] == parent_id), None)
        sub_categories = [c for c in all_categories if c.get("parent_id") == parent_id]

        st.markdown(f"### Step 2 — Specify the issue for **{parent_cat['name']}**")
        if st.button("← Back to Departments"):
            st.session_state["chat_parent_id"] = None
            st.rerun()

        if not sub_categories:
            st.info(f"No sub-categories found for {parent_cat['name']}.")
            return

        cols = st.columns(min(len(sub_categories), 3))
        for i, cat in enumerate(sub_categories):
            with cols[i % 3]:
                with st.container(border=True):
                    st.markdown(f"**{cat['name']}**")
                    if cat.get("description"):
                        st.caption(cat["description"])
                    q_count = len(cat.get("questions", []))
                    st.caption(f"📋 {q_count} required questions")
                    
                    if st.button("Start Chat →", key=f"sub_{cat['id']}", use_container_width=True, type="primary"):
                        with st.spinner("Starting session…"):
                            try:
                                r = _post("/api/chat/start", {"category_id": cat["id"]}, timeout=30)
                                r.raise_for_status()
                                data = r.json()
                                st.session_state["chat_session_id"] = data["session_id"]
                                st.session_state["chat_messages"] = [("assistant", data["message"])]
                                st.session_state["chat_category"] = cat
                                st.session_state["chat_total_questions"] = q_count
                            except Exception as e:
                                st.error(f"Could not start session: {e}")
                                return
                        st.rerun()
        return

    cat = st.session_state["chat_category"]
    session_id = st.session_state["chat_session_id"]
    total_q = st.session_state["chat_total_questions"]

    # ── Completed or Active chat logic follows ─────────────────────────────
    # (Rest of the chat logic remains largely the same, but using the selected subcategory)
    
    # Header row
    hcol1, hcol2 = st.columns([3, 1])
    with hcol1:
        st.markdown(f"**Category:** {cat['name']}  ·  Session `#{session_id}`")
    with hcol2:
        if st.button("↩ Exit Chat", use_container_width=True):
            reset_chat()
            st.rerun()

    # Progress bar and Chat messages logic...
    if st.session_state["chat_completed"]:
        ticket_id = st.session_state["chat_ticket_id"]
        st.success(f"🎉 Ticket **#{ticket_id}** created!", icon="✅")
        ticket = api_fetch_ticket(ticket_id)
        if ticket:
            answers = ticket.get("answers", {})  # API now returns answers directly
            summary_text = ticket.get("summary")
            render_ticket_summary(ticket_id, cat["name"], answers, summary_text)
        if st.button("🔄 New Ticket", type="primary"):
            reset_chat()
            st.rerun()
        return

    # Progress bar
    status = api_fetch_session_status(session_id)
    if status:
        answered = status.get("answered_count", 0)
        total = status.get("total_questions", total_q) or 1
        st.progress(answered / total)
        st.caption(f"Questions answered: {answered} / {total}")

    st.markdown("---")
    for role, content in st.session_state["chat_messages"]:
        with st.chat_message(role):
            st.markdown(content)

    user_input = st.chat_input("Type your reply here…")
    if user_input:
        st.session_state["chat_messages"].append(("user", user_input))
        with st.chat_message("user"): st.markdown(user_input)
        
        with st.chat_message("assistant"):
            with st.spinner("Thinking…"):
                try:
                    r = _post("/api/chat/message", {"session_id": session_id, "user_message": user_input}, timeout=LLM_TIMEOUT)
                    r.raise_for_status()
                    response = r.json()
                    msg = response["assistant_message"]
                    st.markdown(msg)
                    st.session_state["chat_messages"].append(("assistant", msg))
                    if response.get("completed"):
                        st.session_state["chat_completed"] = True
                        st.session_state["chat_ticket_id"] = response.get("ticket_id")
                    st.rerun()
                except Exception as e:
                    st.error(f"Error: {e}")


def render_admin_panel():
    st.title("🔧 Admin Panel")
    tab_create, tab_manage = st.tabs(["➕ Create", "📋 Manage"])

    with tab_create:
        categories = api_fetch_categories()
        main_cats = [c for c in categories if c.get("parent_id") is None]
        
        with st.form("admin_create_form"):
            st.subheader("New Category/Sub-category")
            name = st.text_input("Name *")
            desc = st.text_area("Description")
            
            parent_options = ["None (Main Category)"] + [f"{c['name']} (ID: {c['id']})" for c in main_cats]
            parent_sel = st.selectbox("Parent Category", parent_options)
            
            st.markdown("**Questions** (if this is a sub-category)")
            qs_raw = st.text_area("One question per line", height=100)
            
            if st.form_submit_button("Create"):
                p_id = None
                if parent_sel != "None (Main Category)":
                    p_id = int(parent_sel.split("ID: ")[1].split(")")[0])
                
                q_list = [{"question_text": q.strip(), "sort_order": i} for i, q in enumerate(qs_raw.splitlines()) if q.strip()]
                payload = {"name": name, "description": desc, "parent_id": p_id, "questions": q_list}
                
                try:
                    r = _post("/api/categories", payload)
                    r.raise_for_status()
                    st.success(f"Created {name}")
                    st.rerun()
                except Exception as e:
                    st.error(f"Failed: {e}")

    with tab_manage:
        all_cats = api_fetch_categories()
        for cat in [c for c in all_cats if c.get("parent_id") is None]:
            with st.expander(f"📁 {cat['name']}"):
                st.write(cat["description"])
                sub_cats = [c for c in all_cats if c.get("parent_id") == cat["id"]]
                for sc in sub_cats:
                    st.markdown(f"&nbsp;&nbsp;&nbsp;&nbsp;📄 **{sc['name']}** ({len(sc['questions'])} questions)")
                if st.button(f"Delete {cat['name']}", key=f"del_{cat['id']}"):
                    _delete(f"/api/categories/{cat['id']}")
                    st.rerun()

# ════════════════════════════════════════════════════════════════════════════════
#  ROUTER
# ════════════════════════════════════════════════════════════════════════════════

if nav == "💬 User Chat":
    render_user_chat()
else:
    render_admin_panel()
