# Words in each language

One file per language. Pombagira reads every file here and uses the words of all of them together,
so a person can mix languages and a new language needs no code: copy `en.json`, translate it, open a pull request.

Write words in lower case. Accents do not matter: they are removed before comparing.
A `*` at the end of a word means any ending (`apag*` is apaga, apague, apagar).
A phrase matches its words in order.

| key | what it is for |
|---|---|
| `name` | the language's name, told to the planner so it answers in it |
| `common` | short everyday words, to tell which language a request is in |
| `risky` | words on buttons and links that send, buy, delete or agree. Clicking one asks the person first. Most important: a missing word here means no question. |
| `paste` | words that ask to paste, so "copy the title" only copies |
| `into`, `articles`, `paste_places` | "into the editor": a place to put something also asks to paste |
| `remember`, `forget`, `memory` | asking Pombagira to keep a note, drop it, or say what it keeps |
| `refers` | it, there, the other one: a request with one of these depends on what came before, so its steps are not kept for next time |
| `others` | he, she, they: a request that starts with one tells what someone did, so it was probably misheard |
| `routine` | asking to save or delete a routine |
| `run`, `keep`, `this`, `called`, `with` | "run the routine X with Y" and "save this as a routine called X", understood with no model |
| `save_buttons` | the name of the Save button in a save window |
| `waits` | when, as soon as, if, before: the request may have to wait for something. Then the planner's model is asked whether it does |
| `questions` | how a question starts: it gets an answer in words, so the second chance of a short request (`nearby.py`) leaves it alone |
