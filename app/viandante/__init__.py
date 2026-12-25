"""The image factory of "Le avventure del viandante": characters, enemies and places.

It is a project of its own that lives here for now. What it borrows from the
Locanda (the Google key, Claude, the data folder) goes through bridge.py and nothing
else, so moving it elsewhere means copying this folder and rewriting that file.

    rules.py     what the game needs: styles, poses, layers, and the words for Gemini
    archive.py   subjects, versions, styles and spending, as files an agent can read
    cutout.py    from the painting on a flat colour to a transparent figure
    painter.py   asks for a picture, pays for it, cuts it out
    mannequin.py the character sheet and the mannequins that go with the request of a pose
    questions.py inventing a subject by answering questions, with Claude or without
    routes.py    the page /viandante and its API
"""
