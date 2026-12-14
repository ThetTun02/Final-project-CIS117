# Project:     Vocabulary Quest
# Author:      Thet Tun
# Description: this funtion runs the main app for vocabulary 

import re
from tkinter import *

from database import (
    get_results,
    get_session,
    get_words,
    init_db,
    list_sessions,
    save_score,
    save_session,
)
from gemini_service import generate_quiz, generate_vocabulary, grade_quiz, make_client

LETTERS = "ABCD"  # the labels shown next to the four answer choices


def clean_input(text):
    """Return the text with extra spaces removed, or None if it is not acceptable."""
    text = " ".join(text.split())
    if text and len(text) <= 50 and re.fullmatch(r"[\w\s'&,\-/()]+", text):
        return text
    return None


class Window():
    """The main window. Builds the screen and handles the SUBMIT and SAVED RESULTS buttons."""

    def __init__(self):
        """start the program."""
        self.window = Tk()
        self.window.title("Vocabulary Quest")

        self.conn = init_db(
            
        )
        self.client = None
        self.step = "language"
        self.language = ""
        self.topic = ""
        self.words = []
        self.session_id = None
        self.questions = []
        self.user_answers = []
        self.current_q = 0     

        self.my_label = Label(self.window, text="Enter language: ")
        self.my_label.grid(row=1, column=0, sticky=W)
        self.text_entry = Entry(self.window, width=20)
        self.text_entry.grid(row=2, column=0, sticky=W)
        Button(self.window, text="SUBMIT", width=6, command=self.handle_click).grid(row=3, column=0, sticky=W)
        Button(self.window, text="SAVED RESULTS", width=14, command=self.show_saved).grid(row=3, column=1, sticky=W)
        self.output = Text(self.window, width=75, height=22, wrap=WORD)
        self.output.grid(row=5, column=0, columnspan=2, sticky=W)
        scrollbar = Scrollbar(self.window, command=self.output.yview)
        scrollbar.grid(row=5, column=2, sticky="ns")
        self.output.config(yscrollcommand=scrollbar.set)

        self.window.bind("<Return>", lambda event: self.handle_click())  # Enter key = SUBMIT
        self.show_message("Welcome to Vocabulary Quest!\n\n"
                          "Type the language you want to learn (for example Spanish, "
                          "French or Portuguese), then click SUBMIT.")
        self.text_entry.focus()
        self.window.mainloop()

    # Small helpers for the screen
    def show_message(self, text):
        """Clear the output box and show `text`."""
        self.output.delete("1.0", END)
        self.output.insert(END, text)
        self.output.see("1.0")

    def add_message(self, text):
        """Add `text` to the end of the output box without clearing it."""
        self.output.insert(END, text)

    def set_step(self, step, label_text):
        """Change what SUBMIT will do next and update the label above the entry box."""
        self.step = step
        self.my_label.config(text=label_text)

    def reset(self):
        """Go back to the first step (asking for a language)."""
        self.set_step("language", "Enter language: ")

    def get_client(self):
        """Return the Gemini client, creating it on first use.

        Returns None if the API key is missing.
        """
        if self.client is None:
            try:
                self.client = make_client()
            except RuntimeError as error:
                self.show_message(str(error))
                return None
        return self.client
    
    # The SUBMIT button
    def handle_click(self):
        """Called when SUBMIT is clicked: read the entry box and do the current step."""
        entry = self.text_entry.get().strip()
        self.text_entry.delete(0, END)

        if self.step == "language":
            self.handle_language(entry)
        elif self.step == "topic":
            self.handle_topic(entry)
        elif self.step == "ask_quiz":
            self.handle_ask_quiz(entry)
        elif self.step == "quiz":
            self.handle_quiz_answer(entry)
        elif self.step == "review":
            self.handle_review(entry)

    #learn new words
    def handle_language(self, entry):
        """Step 1: save the language the user typed and ask for a topic."""
        language = clean_input(entry)
        if language is None:
            self.show_message("Please type a language (letters and numbers only, under 50 characters).")
            return
        self.language = language
        self.set_step("topic", "Enter topic: ")
        self.show_message(f"Language: {language}\n\n"
                          "Now type a topic (for example food, travel, school or "
                          "everyday conversations), then click SUBMIT.")

    def handle_topic(self, entry):
        """Step 2: save the topic, ask Gemini for 10 words, save and display them."""
        topic = clean_input(entry)
        if topic is None:
            self.show_message("Please type a topic (letters and numbers only, under 50 characters).")
            return
        client = self.get_client()
        if client is None:
            return
        self.topic = topic

        self.show_message(f"Asking Gemini for {self.language} words about '{topic}'...\n"
                          "Please wait, this can take about 10 seconds.")
        self.window.update()  # make the waiting message appear before Gemini is called
        try:
            self.words = generate_vocabulary(client, self.language, topic)
        except RuntimeError as error:
            self.show_message(f"Sorry, Gemini could not make the words.\n\n{error}\n\n"
                              "Type the topic again and click SUBMIT to retry.")
            return

        self.session_id = save_session(self.conn, self.language, topic, self.words)
        self.show_message(self.format_vocabulary(self.language, topic, self.words))
        self.add_message("Type yes to take a quiz on these words, or no to start over.")
        self.set_step("ask_quiz", "Take a quiz? (yes/no): ")

    def format_vocabulary(self, language, topic, words):
        """Return the list of word dictionaries as text, ready to show in the output box."""
        lines = [f"{language} vocabulary: {topic}\n"]
        for number, w in enumerate(words, 1):
            lines.append(f"{number}. {w['word']}  =  {w['translation']}")
            lines.append(f"     {w['example']}")
            lines.append(f"     {w['example_translation']}\n")
        return "\n".join(lines) + "\n"

    #take a quiz
    def handle_ask_quiz(self, entry):
        """ask Gemini for a quiz; if no, start over."""
        answer = entry.lower()
        if answer in ("no", "n"):
            self.reset()
            self.show_message("OK! Type a new language and click SUBMIT to learn more words.")
        elif answer in ("yes", "y"):
            self.start_quiz()
        else:
            self.add_message("\nPlease type yes or no.")

    def start_quiz(self):
        """Ask Gemini for a quiz."""
        client = self.get_client()
        if client is None:
            return
        self.show_message("Gemini is writing your quiz...\nPlease wait.")
        self.window.update()
        try:
            self.questions = generate_quiz(client, self.language, self.topic, self.words)
        except RuntimeError as error:
            self.show_message(f"Sorry, Gemini could not make the quiz.\n\n{error}\n\n"
                              "Type yes to try again, or no to start over.")
            return
        self.user_answers = []
        self.current_q = 0
        self.set_step("quiz", "Your answer (A/B/C/D): ")
        self.show_question()

    def show_question(self, warning=""):
        """Show the current question with its four choices."""
        q = self.questions[self.current_q]
        lines = [f"Question {self.current_q + 1} of {len(self.questions)}\n", q["question"], ""]
        for letter, option in zip(LETTERS, q["options"]):
            lines.append(f"   {letter}) {option}")
        text = "\n".join(lines) + "\n\nType A, B, C or D and click SUBMIT."
        if warning:
            text += "\n\n" + warning
        self.show_message(text)

    def handle_quiz_answer(self, entry):
        """record the user's answer, then show the next question or the results."""
        letter = entry.upper()
        if len(letter) != 1 or letter not in LETTERS:
            self.show_question("Please type only A, B, C or D.")
            return
        q = self.questions[self.current_q]
        self.user_answers.append(q["options"][LETTERS.index(letter)])  # save the answer TEXT
        self.current_q += 1
        if self.current_q < len(self.questions):
            self.show_question()
        else:
            self.finish_quiz()

    def finish_quiz(self):
        """Grade the quiz in Python, save the score, and show the correct answers."""
        score, total = grade_quiz(self.questions, self.user_answers)
        save_score(self.conn, self.session_id, score, total)

        lines = [f"FINAL SCORE: {score}/{total}  ({score / total:.0%})\n"]
        for number, (q, given) in enumerate(zip(self.questions, self.user_answers), 1):
            lines.append(f"Q{number}. {q['question']}")
            if given == q["answer"]:
                lines.append(f"     Correct: {q['answer']}\n")
            else:
                lines.append(f"     Wrong. Your answer: {given}")
                lines.append(f"     Correct answer: {q['answer']}\n")
        lines.append("Your score was saved. Type a language and click SUBMIT to learn more words,")
        lines.append("or click SAVED RESULTS to review your past work.")
        self.show_message("\n".join(lines))
        self.reset()

    #review saved results
    def show_saved(self):
        """Called when SAVED RESULTS is clicked: list every saved session."""
        sessions = list_sessions(self.conn)
        if not sessions:
            self.show_message("Nothing is saved yet. Learn some words first!")
            return
        lines = ["SAVED SESSIONS\n"]
        for session_id, language, topic, created, attempts, best in sessions:
            best_text = f"best score {best:.0%}" if best is not None else "no quiz taken"
            lines.append(f"  {session_id}.  {language} - {topic}   ({created}, {best_text})")
        lines.append("\nType a session number and click SUBMIT to see its words and scores.")
        lines.append("Leave the box empty and click SUBMIT to go back.")
        self.show_message("\n".join(lines))
        self.set_step("review", "Session number: ")

    def handle_review(self, entry):
        """Show the saved words and quiz scores of the session number the user typed."""
        if entry == "":
            self.reset()
            self.show_message("Type a language and click SUBMIT to learn new words.")
            return
        session = get_session(self.conn, int(entry)) if entry.isdigit() else None
        if session is None:
            self.add_message("\nThat session number doesn't exist. Try again.")
            return

        session_id, language, topic, created = session
        text = self.format_vocabulary(language, topic, get_words(self.conn, session_id))
        text += f"Saved on {created}\n\nQUIZ SCORES\n"
        results = get_results(self.conn, session_id)
        if results:
            for score, total, taken in results:
                text += f"  {taken}:  {score}/{total}  ({score / total:.0%})\n"
        else:
            text += "  No quiz taken yet.\n"
        text += "\nType another session number, or leave the box empty to go back."
        self.show_message(text)


if __name__ == "__main__":
    main_window = Window()