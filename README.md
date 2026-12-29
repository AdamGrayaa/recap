# Recap

Upload a lecture PDF. A minute later you have short notes, a list of terms, a search over every page, and practice questions that come back until you know them.

Visitors can try it with two example lectures. The owner signs in to add their own.

```mermaid
flowchart LR
    S[Student] -->|uploads a PDF| W[Website function]
    W -->|stores the file| B[(Blob Storage)]
    B -->|"new file" event| E[Event Grid]
    E -->|calls| R[Reader function]
    R -->|notes, pages, questions| C[(Cosmos DB)]
    W -->|reads and searches| C
```

## What it does

- **Reads the layout.** A PDF only says "draw these letters here". Recap works out the title, sections and bullet points from sizes and positions, in slides and in documents, in English and French.
- **Writes notes without AI.** It picks the sentences that use the lecture's own important words, and finds definitions by how they are written. Every point links to its page.
- **Asks fair questions.** Match a meaning to its term, or fill a gap. Wrong answers come from the same lecture.
- **Remembers what you know.** A right answer comes back after 1, 3, 7, 14, 30 and 60 days. A wrong one comes back in ten minutes.
- **Searches every page** with BM25, the ranking formula search engines are built on.

## Built with

Python, Azure Functions, Blob Storage, Event Grid, Cosmos DB, Terraform and GitHub Actions. The website is plain HTML, CSS and JavaScript.

There are no passwords or keys between the parts: the app, the database and GitHub all prove who they are with identities.

## Run it on your computer

You need Python 3.13. No Azure account.

    pip install -r requirements-dev.txt
    python dev.py

Open http://localhost:8000 and sign in with the code `test`.

## Test it

    python -m pytest                      # reading, notes, questions, search, sign-in
    cd infra && terraform init -backend=false && terraform test

GitHub also runs the whole app in the real Azure Functions software, with stand-ins for the storage and the database, on every change. See [tests/azure](tests/azure).

## Put it on Azure

[docs/guide.md](docs/guide.md) has the steps, the costs, how each part works, and how to switch it all off.

## Credits

Fonts: Young Serif, Atkinson Hyperlegible Next and Reenie Beanie, all under the SIL Open Font License (see [web/fonts](web/fonts)). The example lectures were written for this project.
