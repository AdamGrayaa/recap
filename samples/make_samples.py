"""Draws the two example lectures that visitors see. Run: python samples/make_samples.py"""

from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

HERE = Path(__file__).parent
WIDE = (960, 540)
GREEN, PINK, INK = HexColor("#1D4B3E"), HexColor("#D93A68"), HexColor("#2A2350")

SLIDES = [
    ("Why the cloud exists", [
        "Buying servers takes weeks, and most of them sit idle outside busy hours.",
        "Cloud computing: renting computing power, storage and networks over the internet, and paying only for what is used.",
        "A cloud provider runs the buildings, the hardware and the electricity, and customers share them.",
        "Costs move from one large purchase to a small monthly bill, which makes trying new ideas cheap.",
    ]),
    ("Regions and availability", [
        "Region: a group of data centres in one area of the world, such as France Central or West Europe.",
        "Availability zone: a separate building inside a region, with its own power, cooling and network.",
        "Putting copies of an application in two zones keeps it running when one building fails.",
        "Choosing a region close to the users lowers latency.",
        "Latency: the time a request needs to travel to the server and back.",
    ]),
    ("Three service models", [
        "Infrastructure as a Service (IaaS): renting virtual machines and networks, while you still install and update everything on them.",
        "Platform as a Service (PaaS): handing your code to the provider, who looks after the operating system and the servers.",
        "Software as a Service (SaaS): using a finished application in the browser, such as an email or calendar tool.",
        "The more the provider manages, the less control you have, and the less work you carry.",
    ]),
    ("Virtual machines and containers", [
        "Virtual machine: a complete computer simulated in software, with its own operating system.",
        "Container: a package that holds an application and everything it needs to run, sharing the operating system of its host.",
        "Containers start in seconds because they do not have to boot an operating system.",
        "The same container image runs on a laptop, in the tests and in production.",
    ]),
    ("Serverless computing", [
        "Serverless: a way of running code where the provider starts it when needed and stops it afterwards.",
        "Serverless functions react to an event, such as a web request, a timer or a new file.",
        "Nothing is running between events, so nothing is billed between events.",
        "Cold start: the extra delay on the first request, while the provider prepares a server for your code.",
        "Long calculations are a poor fit for serverless functions, because each run has a time limit.",
    ]),
    ("Storing data", [
        "Object storage: a service that keeps whole files under a name, such as photos, videos and PDFs.",
        "A database suits small records that are searched and changed often.",
        "Object storage is far cheaper per gigabyte than a database, so large files belong there.",
        "A common design keeps the file in object storage and its description in a database.",
    ]),
    ("Events connect services", [
        "Event: a short message saying that something happened, for example that a file was uploaded.",
        "The service that sends an event does not need to know who receives it.",
        "Loose coupling: a design where services can change or fail without breaking each other.",
        "Events can arrive twice, so the receiving code must be safe to run again.",
        "Idempotent operation: an action that gives the same result whether it runs once or many times.",
    ]),
    ("Scaling", [
        "Vertical scaling: moving to a bigger machine with more memory and processors.",
        "Horizontal scaling: adding more machines that share the work.",
        "A load balancer spreads requests over the healthy machines.",
        "Horizontal scaling only works well when a machine keeps no user data of its own.",
        "Autoscaling adds machines when traffic grows and removes them when it drops.",
    ]),
    ("Who may do what", [
        "Authentication: checking who somebody is, for example with a password or a passkey.",
        "Authorisation: deciding what a known person or program is allowed to do.",
        "Least privilege: giving every person and program only the permissions they need for their task.",
        "Managed identity: an account that Azure gives to an application, so that no password has to be stored.",
        "Most cloud leaks come from wrong settings and lost keys, not from broken encryption.",
    ]),
    ("Infrastructure as code", [
        "Infrastructure as code: describing servers, networks and permissions in files instead of clicking in a portal.",
        "The files are reviewed and versioned like any other code.",
        "Terraform compares the files with what exists and changes only the difference.",
        "Deleting everything and building it again gives the same result.",
    ]),
    ("Paying for it", [
        "Compute is billed by time, storage is billed by gigabyte, and data leaving the cloud is often billed too.",
        "Services that scale to zero cost nothing while nobody uses them.",
        "A budget sends a warning when spending passes a limit, but it does not stop the spending.",
        "Forgotten virtual machines are the most common surprise on a student bill.",
    ]),
]


def slides():
    canvas = Canvas(str(HERE / "introduction-to-cloud-computing.pdf"), pagesize=WIDE, invariant=1)
    canvas.setTitle("Introduction to cloud computing")
    canvas.setFillColor(GREEN)
    canvas.rect(0, 0, *WIDE, fill=1, stroke=0)
    canvas.setFillColor(HexColor("#FFFFFF"))
    canvas.setFont("Helvetica-Bold", 52)
    canvas.drawString(70, 290, "Introduction to")
    canvas.drawString(70, 230, "cloud computing")
    canvas.setFont("Helvetica", 20)
    canvas.drawString(70, 180, "Example lecture, week 1")
    canvas.showPage()
    style = ParagraphStyle("point", fontName="Helvetica", fontSize=21, leading=28, textColor=INK, leftIndent=24, bulletIndent=0)
    for number, (title, points) in enumerate(SLIDES, 2):
        canvas.setFillColor(GREEN)
        canvas.rect(0, 0, 14, 540, fill=1, stroke=0)
        canvas.setFont("Helvetica-Bold", 36)
        canvas.drawString(70, 460, title)
        y = 425
        for point in points:
            paragraph = Paragraph(point, style, bulletText="•")
            _, height = paragraph.wrap(810, 400)
            y -= height
            paragraph.drawOn(canvas, 70, y)
            y -= 13
        canvas.setFillColor(HexColor("#777777"))
        canvas.setFont("Helvetica", 12)
        canvas.drawString(70, 24, "Introduction to cloud computing")
        canvas.drawRightString(900, 24, str(number))
        canvas.showPage()
    canvas.save()


CHAPTER = [
    ("h", "What a database promises"),
    ("p", "A database is a program that stores records and answers questions about them while many people use it at the same time. A folder of files can store records too, but it cannot stop two people from overwriting each other."),
    ("p", "A transaction is a group of changes that either all happen or do not happen at all. Moving money between two accounts needs a transaction, because taking it from one account without adding it to the other would lose it."),
    ("p", "Durability means that a change is still there after a power cut, once the database has confirmed it. Databases reach durability by writing every change to a log on disk before they answer."),
    ("h", "Relational databases"),
    ("p", "A relational database is a database that keeps records in tables with fixed columns. A primary key is a column whose value identifies exactly one row. A foreign key is a column that points at the primary key of another table, and it is how a relational database connects an order to its customer."),
    ("p", "SQL is the language used to ask a relational database for data. Normalisation is the practice of storing each fact in only one place, so that a change never has to be made twice."),
    ("p", "A join combines rows from two tables that share a value. Joins are powerful, but they become slow when the tables are spread over many machines."),
    ("h", "Document databases"),
    ("p", "A document database is a database that stores each record as one flexible document, usually written as JSON. Records in the same collection may have different fields, which suits data whose shape changes often."),
    ("p", "Documents that are read together are stored together. A blog post can hold its own comments, so one read returns the whole page without a join. The price is duplication, because the same author name may be copied into many documents."),
    ("p", "Azure Cosmos DB is a document database that spreads its data over many machines. A partition key is the field that decides which machine a document lives on. A good partition key spreads the traffic evenly and appears in almost every query, because a query without the partition key has to visit every machine."),
    ("h", "Finding things quickly"),
    ("p", "An index is a sorted copy of some fields that lets the database jump straight to the matching records. Without an index, the database performs a full scan. A full scan is a search that reads every record from start to end."),
    ("p", "Every index makes reading faster and writing slower, because each change has to be written to the index as well. Only the fields that are searched deserve an index."),
    ("p", "An inverted index is an index that lists, for every word, the documents that contain the word. Search engines are built on an inverted index. Ranking then puts the best matches first, and a word that appears in few documents counts for more than a word that appears everywhere."),
    ("h", "When copies disagree"),
    ("p", "Replication is the practice of keeping copies of the same data on several machines. Replication protects against a broken machine and brings the data closer to its readers."),
    ("p", "Strong consistency means that every reader sees the latest change immediately. Eventual consistency means that copies may differ for a moment, but become equal when the changes stop. Strong consistency costs time, because the copies have to agree before the database answers."),
    ("p", "The CAP theorem is the observation that a distributed database must choose between consistency and availability when the network between its machines breaks. A bank usually prefers consistency. A social network usually prefers availability, because an old like counter harms nobody."),
    ("h", "Choosing one"),
    ("p", "A relational database is the safe choice when the data has clear relations and the questions are not known in advance. A document database fits when each page of the application needs one document and the traffic is large."),
    ("p", "Many applications use both, and keep large files such as images outside the database in object storage. The choice should follow the questions the application asks, not the fashion of the year."),
]


def chapter():
    name = "Databases: how applications remember"
    title = ParagraphStyle("title", fontName="Times-Bold", fontSize=26, leading=31, textColor=INK, spaceAfter=6 * mm, alignment=TA_LEFT)
    styles = {
        "h": ParagraphStyle("h", fontName="Times-Bold", fontSize=16, leading=20, textColor=PINK, spaceBefore=6 * mm, spaceAfter=2 * mm, keepWithNext=1),
        "p": ParagraphStyle("p", fontName="Times-Roman", fontSize=11.5, leading=16.5, spaceAfter=3 * mm),
    }

    def footer(canvas, _):
        canvas.setFont("Times-Roman", 9)
        canvas.drawCentredString(A4[0] / 2, 12 * mm, f"Example chapter, page {canvas.getPageNumber()}")

    page = SimpleDocTemplate(str(HERE / "databases.pdf"), pagesize=A4, title=name, leftMargin=30 * mm, rightMargin=30 * mm, topMargin=26 * mm, bottomMargin=24 * mm, invariant=1)
    page.build([Paragraph(name, title), Spacer(1, 2 * mm)] + [Paragraph(text, styles[kind]) for kind, text in CHAPTER], onFirstPage=footer, onLaterPages=footer)


if __name__ == "__main__":
    slides()
    chapter()
