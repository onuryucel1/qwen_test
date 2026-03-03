# AI-Powered Support Ticket System (Qwen3.5-2B)

This is an intelligent, locally-hosted support ticket system that leverages **Qwen 3.5 (2B parameters)** via Hugging Face Transformers to automatically collect and synthesize support tickets through a chat interface.

The system acts as a "State-Machine Judge", evaluating user inputs in real-time to determine if they answer required questions, and eventually generates a cohesive natural-language ticket summary based on the conversation.

## Features

- **Local LLM Engine:** Runs entirely locally using `Qwen/Qwen3.5-2B` with 8-bit quantization (`bitsandbytes`) for efficient hardware utilization without relying on external cloud APIs.
- **FastAPI Backend:** Robust REST API providing endpoints for Chat LLM interactions, Admin configurations, and Ticket storage.
- **Streamlit Frontend:** Clean, dual-purpose UI featuring:
  - **Chatbot Interface:** Users engage with the AI to report issues.
  - **Admin Dashboard:** Staff can create custom support categories and define specific "Required Questions" the LLM must ask.
- **Dynamic NLP Summarization:** Once the AI satisfies the checklist of questions, it automatically compiles the scattered answers into a formal, 1st-person issue report.
- **SQLite Database:** Uses SQLAlchemy to durably persist categories, dynamic questions, ticket details, and historical chat logs.

## Architecture

* **Backend:** `FastAPI`, `Uvicorn`, `SQLAlchemy`, `PyTorch`, `Transformers`, `Accelerate`
* **Frontend:** `Streamlit`, `Requests`
* **AI Model:** `Qwen/Qwen3.5-2B` (Loaded locally with memory optimizations)

## Project Structure

```
qwen_test/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI application & entry point
│   │   ├── config.py            # Global settings & Model definition
│   │   ├── database.py          # SQLite engine & sessions
│   │   ├── models.py            # ORM (Category, Question, Ticket, ChatMessage)
│   │   ├── schemas.py           # Pydantic validation
│   │   ├── routers/             # API routes (admin, chat, tickets)
│   │   └── services/
│   │       ├── llm_service.py   # HuggingFace Qwen Inference & Prompts
│   │       └── ticket_service.py # Ticket persistence logic
│   └── requirements.txt
├── frontend/
│   ├── app.py                   # Streamlit UI Navigation
│   ├── pages/                   # Chat UI and Admin UI
│   └── requirements.txt
├── README.md
├── seed_data.py                 # Script to inject mock categories
└── nuke_db.py                   # Dev script to reset database
```

## Setup & Running Locally

### Prerequisites
- Python 3.10+
- (Optional but Recommended) NVIDIA GPU with CUDA for faster LLM inference.

### 1. Backend Setup

Open a terminal in the `backend/` folder:

```bash
cd backend
python -m venv venv
venv\Scripts\activate   # (Windows)
# source venv/bin/activate # (Unix)

pip install -r requirements.txt

# Run the backend Application
python -m app.main
```
*Note: The first time the backend boots, it will download the 2B model weights (~4.5 GB) from Hugging Face.*

### 2. Database Seeding (Optional)

To start with default support categories (e.g., "Bug Report", "Password Reset"), run the scrip at the root:
```bash
python seed_data.py
```

### 3. Frontend Setup

Open a second terminal in the `frontend/` folder:

```bash
cd frontend
python -m venv venv
venv\Scripts\activate

pip install -r requirements.txt

# Run the Streamlit Interface
streamlit run app.py --server.port 8501
```

Access the UI at: `http://localhost:8501`

## How it Works (LLM as a Judge)
Instead of forcing the LLM to maintain a massive context window of the entire chat history and randomly outputting JSON blobs, the system employs an **"LLM as a Judge"** state-machine. 
1. The Backend tracks what question the user needs to answer.
2. The User sends a chat message.
3. The LLM is fed *only* the specific question and the user's latest message, and is strictly prompted to validate whether the answer satisfies the question.
4. If valid, the backend moves to the next question. If invalid, the LLM asks the user to clarify.

---
*Created by [onuryucel]*
