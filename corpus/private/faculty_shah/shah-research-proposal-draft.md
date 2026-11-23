---
id: shah-research-proposal-draft
title: "Project KESTREL-9047: Low-resource Marathi speech intent recognition for campus help desks"
scope: private
owner: faculty_shah
format: docx
doc_type: proposal
issued_by: Prof. Rohan Shah, Department of Computer Engineering
issued_on: 2026-08-18
---

# Project KESTREL-9047: Low-resource Marathi speech intent recognition for campus help desks

Draft v0.3, not submitted. This is a working draft of a proposal for the TCET research seed grant (call for 2026-27, closing 31 August 2026). The seed grant gives up to Rs. 2,00,000 per project for 18 months. Comments from the co-investigator are still to be merged (see Section 11). Do not circulate.

## 1. Proposal Summary
| Field | Details |
|---|---|
| Project code (internal) | KESTREL-9047 |
| Principal Investigator (PI) | Prof. Rohan Shah, Computer Engineering (rohan.shah@tcet.example, Ext. 2241) |
| Co-Investigator | Dr. Pradnya Kelkar, AI & Data Science (pradnya.kelkar@tcet.example) |
| Student research assistants | 2 BE Computer Engineering students (to be selected) |
| Scheme | TCET Research Seed Grant 2026-27 |
| Duration | 18 months (planned 1 October 2026 to 31 March 2028) |
| Amount requested | Rs. 1,75,000 |
| Status | Draft v0.3, not submitted |
| Version history | v0.1 on 28 July 2026; v0.2 on 6 August 2026; v0.3 on 18 August 2026 |

## 2. Abstract
Students and visitors at the campus help desk often ask simple questions in Marathi, Hindi or a mix of both with English. Staff answer the same 10 to 15 kinds of questions every day. This project will build a small spoken-language system that recognises the intent of a short spoken Marathi query (for example "hall ticket kuthe milel?") and maps it to one of 12 help desk intents. Marathi is a low-resource language for speech tasks, so we will collect a consented campus dataset of about 3,000 utterances from 120 speakers, compare a cascaded approach (speech recognition followed by text classification) with an end-to-end approach, and run the better model fully on a local machine at the A-Block help desk. No audio leaves the campus.

## 3. Problem Statement

### 3.1 Current Situation
- The A-Block help desk handles about 180 queries a day in the first two weeks of each semester (help desk register, July 2026).
- Around 70% of these fall into a small set of repeated questions: fees, hall tickets, timetables, certificates and directions.
- Many first-year students and parents are more comfortable asking in Marathi.

### 3.2 Gap
- Commercial voice assistants work poorly on Marathi with Hindi and English code-mixing, and they send audio to external servers.
- Public Marathi speech data is mostly read speech, not short spontaneous queries recorded in noisy corridors.

## 4. Objectives
1. Define a help desk intent set of 12 intents with clear labelling guidelines.
2. Collect and annotate a consented dataset of about 3,000 spoken Marathi and code-mixed queries from 120 speakers.
3. Build and compare two intent recognition approaches: cascaded (speech recognition plus text classifier) and end-to-end.
4. Reach at least 85% intent accuracy on speakers not seen in training (target, not a result).
5. Deploy a prototype kiosk at the A-Block help desk that runs fully offline, with a response time under 2 seconds on a CPU-only machine (target).

## 5. Methodology

### 5.1 Intent Set
The 12 planned intents: fee payment status, hall ticket, exam timetable, class timetable, bonafide certificate, scholarship, lost ID card, library timings, hostel enquiry, placement cell, directions on campus, and "other" (handed over to staff).

### 5.2 Approach A: Cascaded
- Fine-tune an open-source multilingual speech recognition model on public Marathi read speech, then on our campus data.
- Classify the transcript with a small multilingual text encoder fine-tuned on the 12 intents.
- Advantage: each stage can be checked separately. Risk: recognition errors carry into intent errors.

### 5.3 Approach B: End-to-End
- Use a pretrained self-supervised speech encoder with a classification head that predicts the intent directly from audio.
- Advantage: no transcript needed for training. Risk: needs more labelled audio per intent.

### 5.4 Evaluation Method
- Speaker-independent split: 70% train, 15% validation, 15% test, by speaker (no speaker appears in two splits).
- Metrics: intent accuracy, macro F1 across the 12 intents, word error rate for Approach A, and latency on the kiosk hardware.
- Noise test: a separate set of 300 utterances recorded at the help desk during peak hours.

## 6. Dataset Plan

### 6.1 Data Collection
- 120 speakers: students, staff and parents who volunteer; target at least 40% female speakers and at least 30 speakers aged above 35.
- 25 utterances per speaker, about 3,000 utterances, roughly 6 hours of audio.
- Recorded at 16 kHz on 4 USB condenser microphones and 2 portable recorders, in a quiet room and at the help desk.

### 6.2 Consent and Privacy
- Written consent from every speaker on a form approved by the Institute Ethics Committee before any recording.
- Speakers are given pseudonymous ids (for example SPK-031). Names are kept only on the paper consent forms in a locked cabinet in the department.
- Audio and labels are stored only on the department research server. No audio is uploaded to any cloud service.
- A speaker can withdraw within 30 days of recording and their audio will be deleted.

### 6.3 Annotation
- Each utterance gets a transcript in Devanagari and one intent label.
- Two student annotators label every utterance. Target agreement: Cohen's kappa of at least 0.8; disagreements are settled by the PI.
- Labelling guidelines will be frozen after a pilot of 200 utterances.

## 7. Budget
Purchases follow the institute purchase rules: items from Rs. 25,000 to Rs. 2,00,000 need three quotations and Purchase Committee approval; items below Rs. 25,000 need one quotation and HoD approval.

| No. | Budget Head | Details | Amount (Rs.) |
|---|---|---|---|
| 1 | Recording equipment | 4 USB condenser microphones and 2 portable recorders | 28,000 |
| 2 | Compute | External GPU hours for fine-tuning (institute GPU server used where free) | 30,000 |
| 3 | Speaker honorarium | 120 speakers at Rs. 250 each | 30,000 |
| 4 | Annotation | 2 student annotators, 6 months, Rs. 3,000 per month each | 36,000 |
| 5 | Kiosk prototype | 2 single-board computers, microphone arrays, touch displays and enclosures | 24,000 |
| 6 | Consumables | Consent forms, printing, storage media | 4,000 |
| 7 | Dissemination | Publication charges for one conference or journal paper | 15,000 |
| 8 | Contingency | Unforeseen costs | 8,000 |
| | Total | | 1,75,000 |

The total of Rs. 1,75,000 is within the seed grant limit of Rs. 2,00,000. Conference registration is not included, because it is covered separately under the conference support scheme.

## 8. Timeline (18 Months)
| Phase | Months | Planned Dates | Work | Deliverable |
|---|---|---|---|---|
| 1 | 1 to 3 | Oct 2026 to Dec 2026 | Literature review, intent set, ethics approval, equipment purchase | Intent guidelines; ethics approval letter |
| 2 | 4 to 7 | Jan 2027 to Apr 2027 | Data collection from 120 speakers | Raw audio, about 3,000 utterances |
| 3 | 5 to 9 | Feb 2027 to Jun 2027 | Transcription and intent annotation | Annotated dataset, agreement report |
| 4 | 8 to 12 | May 2027 to Sep 2027 | Approach A and Approach B models; comparison | Model comparison report |
| 5 | 13 to 15 | Oct 2027 to Dec 2027 | Kiosk prototype and 4-week pilot at the A-Block help desk | Working kiosk; pilot log |
| 6 | 16 to 18 | Jan 2028 to Mar 2028 | Final evaluation, paper writing, final report | Paper submission; final report to Dean, R&D |

Progress reports go to the Dean, Research and Development every 6 months (March 2027, September 2027, March 2028).

## 9. Expected Outcomes
- An internal, consented dataset of about 3,000 annotated Marathi and code-mixed help desk queries.
- A comparison of cascaded and end-to-end intent recognition for low-resource Marathi.
- A working offline kiosk prototype piloted at the A-Block help desk.
- At least one paper submitted to a Scopus-indexed conference or journal.
- Open-source release of the code and labelling guidelines (not the audio).
- Two BE students trained in speech processing; possible extension into a BE project for 2027-28.

## 10. Risks and Mitigation
| Risk | Likelihood | Mitigation |
|---|---|---|
| Fewer than 120 volunteer speakers | Medium | Start with students in October; add staff and parents during admissions in 2027 |
| Heavy code-mixing lowers accuracy | High | Allow code-mixed transcripts; add 20% code-mixed utterances on purpose |
| Corridor noise at the help desk | High | Separate noise test set; noise augmentation during training |
| Ethics approval delayed | Low | Submit the consent form with the proposal; start the literature review in parallel |
| Low annotator agreement | Medium | Pilot of 200 utterances; revise guidelines before full labelling |
| Delay in equipment purchase | Low | Equipment items are below Rs. 30,000 each; begin with existing department microphones |

## 11. Open Items Before Submission (Draft Notes)
- Merge Dr. Pradnya Kelkar's comments on Section 5.3 (pending since 14 August 2026).
- Get the HoD's recommendation from Dr. Rekha Nair, HoD, Computer Engineering.
- Attach the draft consent form and three quotations for the recording equipment (Rs. 28,000, so it needs Purchase Committee approval). Only two quotations received so far.
- Submit through the Office of the Dean, Research and Development (Dr. Arvind Menon, dean.rnd@tcet.example) before the call closes on 31 August 2026.
