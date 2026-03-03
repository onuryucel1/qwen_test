"""
LLM Service — "LLM as a Judge" (State-Machine Strategy)

Design goals:
  1. The backend manages the state machine (current question index).
  2. The LLM only evaluates one specific question at a time.
  3. Output is a strict binary JSON: valid (true/false) + extracted answer.
  4. CPU/GPU efficiency: bfloat16 on CUDA / MPS, float32 on CPU.
"""

import json
import logging
import re
import threading
from typing import Optional

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

from app.config import MODEL_NAME, MAX_NEW_TOKENS, TEMPERATURE

logger = logging.getLogger(__name__)

# ── Singleton state ───────────────────────────────────────────────────────────
_lock = threading.Lock()
_tokenizer: Optional[AutoTokenizer] = None
_model: Optional[AutoModelForCausalLM] = None
_device: str = "cpu"


# ── Model loading ─────────────────────────────────────────────────────────────

def _get_device() -> str:
    if torch.cuda.is_available():
        return "cuda"
    if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def _get_dtype(device: str):
    if device == "cuda":
        return torch.bfloat16
    if device == "mps":
        return torch.float16
    return torch.float32


def get_model():
    """
    Return (tokenizer, model) singleton.
    Thread-safe double-checked locking.
    """
    global _tokenizer, _model, _device
    if _model is None:
        with _lock:
            if _model is None:
                _device = _get_device()
                dtype = _get_dtype(_device)
                logger.info("Loading %s on %s (dtype=%s)…", MODEL_NAME, _device, dtype)

                _tokenizer = AutoTokenizer.from_pretrained(
                    MODEL_NAME,
                    trust_remote_code=True,
                )

                from transformers import BitsAndBytesConfig
                quantization_config = BitsAndBytesConfig(load_in_8bit=True) if _device == "cuda" else None

                _model = AutoModelForCausalLM.from_pretrained(
                    MODEL_NAME,
                    torch_dtype=dtype,
                    device_map="auto",
                    trust_remote_code=True,
                    low_cpu_mem_usage=True,
                    quantization_config=quantization_config,
                    attn_implementation="sdpa",
                )
                _model.eval()

                try:
                    _model = torch.compile(_model, mode="reduce-overhead")
                    logger.info("torch.compile applied.")
                except Exception as exc:
                    logger.warning("torch.compile skipped: %s", exc)

                logger.info("Model ready on %s.", _device)
    return _tokenizer, _model


# ── Prompt construction ───────────────────────────────────────────────────────

_FEW_SHOT_EXAMPLES = """
### Example 1 — Valid Answer
Question to ask: "Hangi işletim sistemini kullanıyorsunuz?"
User replied: "Windows 11 kullanıyorum"
Expected JSON Output:
{"is_valid": true, "extracted_answer": "Windows 11", "reason_if_invalid": ""}

### Example 2 — Invalid / Off-topic
Question to ask: "Aldığınız hata mesajı nedir?"
User replied: "Bana bir fıkra anlat"
Expected JSON Output:
{"is_valid": false, "extracted_answer": "", "reason_if_invalid": "Destek talebine odaklanmalısınız. Lütfen sorulan soruyu yanıtlayın."}

### Example 3 — Vague / Needs clarification
Question to ask: "Daha önce kurulum yaptınız mı?"
User replied: "Belki"
Expected JSON Output:
{"is_valid": false, "extracted_answer": "", "reason_if_invalid": "Lütfen daha net bir cevap verin. Daha önce aynı bilgisayara kurulum yaptınız mı? (Evet/Hayır)"}
"""

def _build_evaluation_prompt(current_question: str) -> str:
    return f"""### ROLE
You are an AI Support Judge. Your ONLY job is to evaluate if the user's latest message answers the current required question.

### CURRENT QUESTION
"{current_question}"

### INSTRUCTIONS
1. Read the user's latest message.
2. Decide if the message is a reasonable attempt to answer the CURRENT QUESTION.
   CRITICAL: You MUST be extremely lenient. Users will give very short, casual, or simple answers (e.g. answering "Why are you leaving?" with "I don't use it anymore" or "too expensive" is PERFECTLY VALID).
3. If it is a plausible answer, set "is_valid" to true and extract the precise answer into "extracted_answer".
4. ONLY if the answer is completely off-topic (e.g. telling a joke) or entirely blank, set "is_valid" to false and write a polite follow-up in "reason_if_invalid".

{_FEW_SHOT_EXAMPLES}

### OUTPUT FORMAT (MANDATORY)
You MUST reply with ONLY a single JSON object. Do not include markdown blocks, explanations, or any text outside the JSON.
Schema:
{{"is_valid": <true/false>, "extracted_answer": "<string>", "reason_if_invalid": "<string>"}}
"""

# ── Response parsing ────────────────────────────────────────────────────────

def _parse_eval_output(text: str) -> dict:
    """Safe parsing for the LLM evaluation."""
    text = text.strip()
    
    # Layer 1: direct parse
    try:
        data = json.loads(text)
        if "is_valid" in data:
            return data
    except (json.JSONDecodeError, ValueError):
        pass

    # Layer 2: regex fallback
    is_valid = False
    m_valid = re.search(r'"is_valid"\s*:\s*(true)', text, re.IGNORECASE)
    if m_valid:
        is_valid = True

    extracted = ""
    m_ext = re.search(r'"extracted_answer"\s*:\s*"([^"]*)"', text)
    if m_ext:
        extracted = m_ext.group(1)

    reason = "Lütfen soruyu tekrar kontrol edip net bir cevap verir misiniz?"
    m_reason = re.search(r'"reason_if_invalid"\s*:\s*"([^"]*)"', text)
    if m_reason:
        reason = m_reason.group(1)

    return {
        "is_valid": is_valid,
        "extracted_answer": extracted,
        "reason_if_invalid": reason
    }


# ── Public API ────────────────────────────────────────────────────────────────

def evaluate_answer(
    current_question: str,
    user_latest_message: str,
) -> dict:
    """
    Evaluate if the user's latest message answers the current question.
    
    Returns:
        {
          "is_valid": bool,
          "extracted_answer": str,
          "reason_if_invalid": str,
        }
    """
    tokenizer, model = get_model()

    system_prompt = _build_evaluation_prompt(current_question)
    
    # For extraction, we only need the current question context and the user's current reply. 
    # Long chat history confuses the model, so we truncate it to just the system instruction and the user input.
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_latest_message}
    ]

    try:
         text = tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
            enable_thinking=False,
        )
    except TypeError:
         text = tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
        )

    inputs = tokenizer(text, return_tensors="pt").to(model.device)
    input_len = inputs["input_ids"].shape[1]

    with torch.inference_mode():
        output_ids = model.generate(
            **inputs,
            max_new_tokens=150,           # Short generation for JSON evaluator
            temperature=0.1,              # Low temp for deterministic judge
            do_sample=True,
            pad_token_id=tokenizer.eos_token_id,
            eos_token_id=tokenizer.eos_token_id,
        )

    new_ids = output_ids[0][input_len:]
    raw_output = tokenizer.decode(new_ids, skip_special_tokens=True).strip()
    logger.debug("Evaluation raw output: %s", raw_output[:300])

    result = _parse_eval_output(raw_output)
    
    # Fallback normalisation
    result.setdefault("is_valid", False)
    result.setdefault("extracted_answer", "")
    result.setdefault("reason_if_invalid", "Anlayamadım. Lütfen soruya uygun bir yanıt verin.")

    return result


def get_opening_message(required_questions: list[str], category_name: str) -> str:
    """
    Return a deterministic opening message.
    """
    first_q = required_questions[0] if required_questions else "Nasıl yardımcı olabilirim?"
    return (
        f"Merhaba! **{category_name}** talebiniz için size yardımcı olacağım. "
        f"Ekibimizin sorunu çözebilmesi için birkaç kısa sorum olacak.\n\n"
        f"İlk sorumuz: **{first_q}**"
    )

def generate_ticket_summary(category_name: str, answers: dict[str, str]) -> str:
    """
    Generate a natural language summary of the ticket based on the user's collected answers.
    """
    tokenizer, model = get_model()

    answers_text = "\n".join([f"- **{q}**: {a}" for q, a in answers.items()])
    
    prompt = f"""### ROL
Sen, sorulan soruları ve kullanıcının verdiği yanıtları alıp, bunları kullanıcının ağzından (1. tekil şahıs) yazılmış, akıcı ve eksiksiz bir "Destek Talebi Metni"ne dönüştüren bir dil modelisin. 
Amacın özetlemek değil, verilen tüm bilgileri doğal bir dille ifade içeren tek bir metin haline getirmektir.

### KESİN KURALLAR
1. Metni KESİNLİKLE kullanıcının kendi ağzından yaz (Örn: "...kullanıyorum", "...sorunu yaşıyorum", "...talep ediyorum").
2. Sana verilen "Soru-Cevap" listesindeki TÜM detayları metnin içine doğal bir şekilde yedir. Hiçbir bilgiyi atlama veya eksiltme.
3. SADECE sana verilen bilgileri kullan. İsim, e-posta, kullanıcı adı gibi sana verilmeyen hiçbir veriyi ASLA uydurma (halüsinasyon yapma).
4. Çıktıda "Merhaba", "Saygılar", "İyi günler" gibi selamlaşma veya veda kelimeleri KULLANMA. Doğrudan talebi yaz.

### ÖRNEK
- Soru: Hangi işletim sistemini kullanıyorsunuz? Yanıt: linux
- Soru: Sorun nedir? Yanıt: bilgisayarı açtım bir anda ekran beyaz oldu
- Soru: Aldığınız hata mesajı nedir? Yanıt: 404
Oluşturulacak Çıktı: "Linux işletim sistemini kullanıyorum. Bilgisayarı açtığımda bir anda ekran beyaz oldu ve 404 hata mesajı aldım. Bu sorunun çözümü için destek talep ediyorum."

### SIRA SENDE

#### KATEGORİ
{category_name}

#### MÜŞTERİNİN CEVAPLARI
{answers_text}

#### OLUŞTURULACAK ÇIKTI:
"""

    messages = [{"role": "user", "content": prompt}]
    
    try:
         text = tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
            enable_thinking=False,
        )
    except TypeError:
         text = tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
        )

    inputs = tokenizer(text, return_tensors="pt").to(model.device)
    input_len = inputs["input_ids"].shape[1]

    with torch.inference_mode():
        output_ids = model.generate(
            **inputs,
            max_new_tokens=300,
            temperature=0.01,
            do_sample=False,
            pad_token_id=tokenizer.eos_token_id,
            eos_token_id=tokenizer.eos_token_id,
        )

    new_ids = output_ids[0][input_len:]
    summary = tokenizer.decode(new_ids, skip_special_tokens=True).strip()
    return summary


