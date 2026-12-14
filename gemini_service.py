# Project:     Vocabulary Quest
# Author:      Thet Tun
# Description: uses the Gemini API to generate vocabulary words and quiz questions.

import json
import os
import random
import re
import sys

try:
    from google import genai
    from google.genai import types
except ImportError:
    sys.exit("Missing dependency. Install it with:  pip install google-genai")

# --- Settings ---------------------------------------------------------------
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")  # Gemini model name
NUM_WORDS = 10          # how many vocabulary words to request
NUM_QUESTIONS = 10      # how many quiz questions to request
MIN_QUESTIONS = 5       # a quiz must have at least this many valid questions
QUESTION_TYPES = {"translation", "fill_in_blank", "meaning_match"}


def make_client():
    """Create and return a Gemini client using the API key in the environment.

    Raises RuntimeError if GEMINI_API_KEY (or GOOGLE_API_KEY) is not set.
    """
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise RuntimeError(
            "No API key found.\nSet the GEMINI_API_KEY environment variable, "
            "then restart the app.\nGet a key at https://aistudio.google.com/apikey"
        )
    return genai.Client(api_key=key)


def parse_json(text):
    """Convert Gemini's reply text into Python data (lists/dictionaries).

    Gemini sometimes wraps JSON in ```json fences, so those are removed first.
    """
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    return json.loads(text)


def nonempty_str(value):
    """Return True if value is a string that is not blank."""
    return isinstance(value, str) and value.strip() != ""


def validate_words(data):
    """Check Gemini's vocabulary reply and return a clean list of word dictionaries.

    Each dictionary has the keys: word, translation, example, example_translation.
    Raises ValueError if the reply is missing words or fields.
    """
    if isinstance(data, dict):  # the model sometimes wraps the list in an object
        data = next((v for v in data.values() if isinstance(v, list)), None)
    if not isinstance(data, list) or len(data) < NUM_WORDS:
        raise ValueError(f"expected a list of {NUM_WORDS} words")

    words = []
    for item in data[:NUM_WORDS]:
        fields = ("word", "translation", "example", "example_translation")
        if not isinstance(item, dict) or not all(nonempty_str(item.get(f)) for f in fields):
            raise ValueError("a word entry was missing a field")
        words.append({f: item[f].strip() for f in fields})
    return words


def validate_quiz(data):
    """Check Gemini's quiz reply and return a clean list of question dictionaries.

    Each dictionary has: type, question, options (4 strings), answer (one of the options).
    Invalid questions are skipped. Raises ValueError if fewer than MIN_QUESTIONS remain.
    """
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), None)
    if not isinstance(data, list):
        raise ValueError("expected a list of questions")

    questions = []
    for item in data:
        if not isinstance(item, dict):
            continue
        options = item.get("options")
        answer = item.get("answer")
        if (
            item.get("type") in QUESTION_TYPES
            and nonempty_str(item.get("question"))
            and isinstance(options, list)
            and len(options) == 4
            and all(nonempty_str(o) for o in options)
            and len(set(o.strip() for o in options)) == 4
            and nonempty_str(answer)
            and answer.strip() in [o.strip() for o in options]
        ):
            options = [o.strip() for o in options]
            random.shuffle(options)  # don't trust the model's answer positions
            questions.append(
                {
                    "type": item["type"],
                    "question": item["question"].strip(),
                    "options": options,
                    "answer": answer.strip(),
                }
            )
    if len(questions) < MIN_QUESTIONS:
        raise ValueError(f"only {len(questions)} valid questions (need {MIN_QUESTIONS}+)")
    return questions


def ask_gemini_json(client, prompt, validate, retries=3):
    """Send a prompt to Gemini, parse the JSON reply, and validate it.

    The request is retried up to `retries` times if the network fails or the
    reply is not in the expected format. Raises RuntimeError if every attempt fails.
    """
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.7,
                ),
            )
            return validate(parse_json(response.text))
        except Exception as exc:  # network errors, bad JSON, failed validation
            last_error = exc
            print(f"  (attempt {attempt}/{retries} failed: {exc})")
    raise RuntimeError(f"Gemini request failed after {retries} attempts: {last_error}")


def generate_vocabulary(client, language, topic):
    """Ask Gemini for NUM_WORDS vocabulary words and return them as a list of dictionaries."""
    prompt = f"""You are a language teacher. Generate exactly {NUM_WORDS} useful {language}
vocabulary words related to the topic "{topic}" for a beginner/intermediate learner.

Return ONLY a JSON array of {NUM_WORDS} objects with these keys:
  "word": the word in {language}
  "translation": its English translation
  "example": a short natural sentence in {language} using the word
  "example_translation": the English translation of that sentence

All {NUM_WORDS} words must be different."""
    return ask_gemini_json(client, prompt, validate_words)


def generate_quiz(client, language, topic, words):
    """Ask Gemini to build a multiple-choice quiz from `words`; return a list of question dictionaries."""
    vocab_json = json.dumps(words, ensure_ascii=False)
    prompt = f"""Create a multiple-choice quiz with exactly {NUM_QUESTIONS} questions testing
these {language} vocabulary words (topic: "{topic}"):

{vocab_json}

Mix these question types:
  "translation": ask for the correct English translation of a {language} word
  "fill_in_blank": give a {language} sentence with a blank (____) and ask which word completes it
  "meaning_match": give an English meaning and ask which {language} word matches it

Return ONLY a JSON array. Each item must have:
  "type": one of "translation", "fill_in_blank", "meaning_match"
  "question": the question text
  "options": exactly 4 different answer strings
  "answer": the correct option, copied EXACTLY from "options"

Wrong options should be plausible (ideally other words from the list). Each question
must have exactly one correct answer."""
    return ask_gemini_json(client, prompt, validate_quiz)


def grade_quiz(questions, user_answers):
    """Grade the quiz in Python (not by Gemini) and return (score, total).

    `user_answers` holds the option text chosen for each question (None if skipped).
    """
    score = sum(1 for q, a in zip(questions, user_answers) if a == q["answer"])
    return score, len(questions)