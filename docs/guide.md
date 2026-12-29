# How Recap works

## The path of one PDF

1. You choose a PDF. The **website function** checks it, writes "waiting" in the database, and stores the file. This takes a second or two, and then you are free to go.
2. **Blob Storage** tells **Event Grid** that a new file arrived.
3. Event Grid calls the **reader function**. It works out the structure, writes the notes and questions, and saves them in **Cosmos DB**.
4. Your browser has been asking every few seconds whether the lecture is ready, and now shows it.

If the reader fails, Event Grid calls it again a little later, up to ten times. If the PDF itself is the problem, the lecture says what to do about it.

## Where things are

| File | Its job |
| --- | --- |
| `function_app.py` | The two functions Azure runs. It only connects Azure to the code below |
| `recap/reader.py` | PDF to title, sections, paragraphs and bullet points |
| `recap/text.py` | Words, sentences, and telling English from French |
| `recap/notes.py` | Picks the main points and finds the terms |
| `recap/cards.py` | Makes the questions and their wrong answers |
| `recap/search.py` | Ranks pages for a search |
| `recap/review.py` | Decides when a question comes back |
| `recap/study.py` | What happens behind each button |
| `recap/library.py`, `recap/files.py` | The database and the file storage, each with a version in memory for tests |
| `recap/web.py` | Web requests, signing in, and who may do what |
| `web/` | The website |
| `infra/main.tf` | Everything on Azure, written as code |
| `infra/setup.sh` | The one-time setup that lets GitHub publish |
| `.github/workflows/deploy.yml` | What GitHub does on every change |

A good order to read them in: `study.py`, `function_app.py`, `reader.py`, `main.tf`.

## Put it on Azure

You need a full Azure subscription, such as Azure for Students. Open [Azure Cloud Shell](https://shell.azure.com), choose **Bash**, and run these one at a time:

    gh auth login --hostname github.com --git-protocol https --web
    gh repo clone AdamGrayaa/recap
    bash recap/infra/setup.sh

The script shows the costs and waits for you to type `yes`. At the end it shows your **access code** once. Save it in your password manager.

The first deployment takes about 15 minutes. Watch it in the repository's [Actions tab](https://github.com/AdamGrayaa/recap/actions), where the address of your site appears in the summary.

Lost the code, or somebody else has it? Make a new one, which signs everybody out:

    NEW_CODE=yes bash recap/infra/setup.sh

If a step fails, read the message, fix it and run the script again. If Azure says a region is full, choose another: `LOCATION=swedencentral bash recap/infra/setup.sh`.

## What it costs

| Part | Free amount | What Recap uses |
| --- | --- | --- |
| Cosmos DB | [1000 request units a second and 25 GB, for good](https://learn.microsoft.com/azure/cosmos-db/free-tier), one database per subscription | Exactly 1000. The account refuses more |
| Functions | [250,000 runs and 100,000 GB-seconds a month](https://azure.microsoft.com/pricing/details/functions/) | One visit is about ten short runs, so roughly 5,000 visits fit |
| Event Grid | [100,000 events a month](https://azure.microsoft.com/pricing/details/event-grid/) | One per upload |
| Logs | 5 GB a month | At most 0.1 GB a day, then logging pauses |
| Blob Storage | Not free on a student subscription | About 2 cents per GB per month. The app and 50 lectures are far below 1 GB |

So the expected bill is a few cents a year, for storage. Two honest warnings:

- Microsoft's price page says the free amount for Functions is for "paid, consumption subscriptions". If it turns out not to count for student credit, 1,000 visits cost about 50 cents.
- A program that keeps calling the site day and night would use up the free amount and then the credit. The app never runs more than two copies, which slows that down but does not stop it. A student subscription switches off when the credit is gone, and does not charge a card.

To be warned early, open Cost Management in the Azure portal and add a budget of 1 dollar. See what was spent there too.

## Switch it off

This deletes everything on Azure, including your lectures:

    az group delete --name recap
    az group delete --name recap-setup

Then delete the `AZURE_CLIENT_ID` variable in the repository's settings (Secrets and variables, Actions, Variables), so GitHub stops trying to publish.

## Limits

- One owner. Friends can't have their own lectures yet.
- 20 MB and 300 pages per PDF, and 100 lectures.
- Scanned pages have no text, so they can't be read.
- Without AI, some questions are easy or odd. "Remove this question" gets rid of them.
- Every page that contains one of the searched words is ranked in Python. That is fast for 100 lectures, and would be the first thing to change for 10,000.
