# Security

Pombagira types, clicks and sees the screen of the person who runs it. A flaw can let someone else do the same, so
reports are very welcome.

## Reporting

Please do not open a public issue. Use **Report a vulnerability** on the repository's Security tab
(https://github.com/lorenzo-leuck/pombagira-computer-use/security/advisories/new). Say what an attacker needs, what
they can do, and how to reproduce it. You will get an answer as soon as possible; this is a small project kept on
free time, so please allow some days. Fixes are made in private and published with credit to you, unless you prefer
otherwise.

Only the newest code on `main` is supported.

## What counts

The rules in the README's Security section are the promise. Anything that breaks one of them is in scope, for example:

- another program, a sandboxed app or a web page starting Pombagira, using the GNOME extension, or sending it words;
- text on the screen, in a page or in a file making it act as if the person had asked;
- an action that needs the person's yes (sending, deleting, paying, closing) happening without it;
- keys, recordings or the screen permission reaching other programs or leaving the computer when they should not.

Out of scope: problems that need someone who can already run programs as you to do more than the README says such a
program can, and anything in the models or services it uses (report those to their makers).
