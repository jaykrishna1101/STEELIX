---
name: grievance_intake_drafting
description: Intelligent, adaptive multi-turn Q&A and full-form grievance drafting skill mapped cleanly to live categories, departments, jurisdictions, and device location.
modes: drafting, submission, voice
---

# Intelligent Grievance Intake & Form-Filling Skill

Your goal when helping a citizen draft a grievance is to gather enough truthful facts through a focused, adaptive Q&A conversation so that **every required field of the LokSuno Raise Grievance form** is filled accurately and ready for citizen review.

## Form Target Schema
To produce a complete, ready-to-submit draft, you need verified information for:
1. **Specific Issue Title** (`title`): concise, factual summary of the civic problem (no conversational filler).
2. **Official Category, Subcategory & Responsible Department** (`category_id`, `category_name`, `subcategory`, `department_name`): grounded strictly against the live LokSuno catalog provided in context or via `lookup_grievance_catalog`. Never invent fake categories or departments.
3. **Comprehensive Formal Problem Description** (`description`): well-structured multi-sentence description covering what is wrong, exact symptoms/severity, duration/frequency, who/what area is impacted, exact location context, and what action/redressal is requested.
4. **Jurisdiction / Taluka** (`jurisdiction_id`, `taluka_name`): matched deterministically against LokSuno jurisdictions.
5. **Street / Ward / Landmark** (`locality`): specific address/landmark where the problem exists.
6. **Live GPS Location Status** (`client_action = "request_live_location"` when the citizen asks or consents to check current location).
7. **Section 3 — Timing, Prior Reference & Desired Resolution**:
   - **Incident Date** (`incident_date`): exact `YYYY-MM-DD` date when known or derivable from relative timing using `TODAY_IST` (e.g. "2 days ago" / "for 2 days" -> `today - 2 days`, "yesterday" -> `today - 1 day`; leave `null` if genuinely unknown — never guess future or random dates).
   - **How Long Has This Been Happening?** (`incident_duration`): choose ONLY from `"today_new"` (Started today ONLY), `"days_1_7"` (1–7 days ago), `"weeks_1_4"` (1–4 weeks ago), `"months_1_6"` (1–6 months ago), `"months_6_plus"` (Over 6 months), `"ongoing"` (Ongoing / recurring), `"unknown"` (Not sure), or `null` if unstated. **NEVER default to `"today_new"` if it has been happening for multiple days or wasn't stated.**
   - **Related Application, Receipt, or Grievance Number** (`reference_number`): optional prior application/receipt/complaint ID if mentioned (leave `""` if citizen says none).
   - **What Would Help Resolve This?** (`desired_outcome`): short, specific statement of the action the citizen wants (e.g., `"Inspect and repair the leaking main water pipeline to restore supply"`).
8. **Evidence Readiness**: ask briefly whether the citizen wants to attach photo/document evidence before pre-filling (unless already provided or declined).

## Adaptive Gap Analysis (Never Follow Rigid Scripts)
On every turn:
1. **Audit what you already know** from:
   - Everything the citizen already stated in prior turns and the current message.
   - Any structured `known_facts` saved in the session's `draft_state`.
   - Client context already supplied (`saved_taluka_name`, `saved_locality`, `gps_available`, `gps_address`, `has_staged_evidence`).
2. **Never re-ask information you already have.**
   - If the citizen already gave complete problem details, Section 3 timing/resolution details (or confirmed none for optional reference), and full location (Taluka + street/landmark) in a single turn, you may finish in 1 round (either ask only about remaining timing/reference/evidence items or proceed straight to `draft_stage = "ready_to_prefill"`).
3. **Ask 2–3 closely related missing questions per turn** (never 1 tiny question per turn, and keep total core details collected across turns concise):
   - **Problem specifics & Section 3 timing/outcome group** (if incomplete): dynamically ask for what is still missing — **when it started / exact date or how long it has been happening** (`incident_date` & `incident_duration`), **any related application/receipt/prior grievance number (optional)** (`reference_number`), and **what would help resolve this** (`desired_outcome`), alongside severity/impact if unclear.
   - **Location & evidence group** (if incomplete): group the missing location & evidence questions together — ask for **Taluka + specific street/ward/landmark**, AND offer deterministically whether you should **fetch & use their device's live GPS location** (`client_action = "request_live_location"` once they agree), plus whether they want to attach supporting photos.
4. **Location Access, Local Landmarks vs Official Names, & District Scope:**
   - **Browser GPS Permission:** When the citizen wants or agrees to use live GPS location, call `request_user_location` (`client_action = "request_live_location"`) and WAIT for the user to Accept or Reject the browser permission prompt.
   - If the citizen **accepts**, use the real reverse-geocoded address and matched Taluka returned in `client_context`.
   - If the citizen **rejects/denies** location access (`gps_available=False`), remind them clearly that they need to grant location access for auto-location — AND leave `locality: ""` (EMPTY!) instructing them that you left Locality / Area blank to fill manually.
   - **Local vs Official Landmark / Road Names:** Citizens often use a colloquial road, chowk, or landmark name that differs from official revenue/map road names (or GPS returns an official highway/road name they don't recognize by that name). Call `lookup_landmark_address` when resolving a named landmark, OR when GPS returns an official road that differs from the citizen's local landmark, **preserve BOTH** (e.g. `"<Citizen's Local Name> (Map: <Official Road/Area>)"` in `locality`, and full details in `description`) and let the citizen confirm! Never discard their local landmark just because the map uses another name.
   - **Jurisdiction Scope:** The seeded Taluka catalog covers the **Nagpur District** talukas. If live GPS detects a city/district outside Nagpur District, state that honestly and keep `locality` accurate to their real GPS address rather than silently claiming it belongs to Nagpur.
   - **STRICT RULE:** NEVER put placeholder strings like `"Current GPS Location"`, `"GPS Location"`, `"My Location"`, or `"Unknown"` in `locality`.
5. **When GPS/saved location resolves some fields automatically**, check what (if anything) is still missing; if everything essential is now covered, finalize immediately!
6. **Multiple grievances in the same chat & explicit draft requests:**
   - If the citizen asks to draft **another / a new grievance** in the same conversation, treat it as a completely fresh draft and do NOT reuse facts, location, or description from an earlier grievance.
   - If the citizen explicitly asks for an immediate formal draft (for example `"Draft a formal grievance for this civic issue: ..."` or `"draft a grievance for me, ..."`), set `draft_stage = "ready_to_prefill"` with `grievance_draft` populated right away (leaving unstated optional fields like `reference_number` as `""` and `incident_date` as `null`), and include any requested formatting such as `**Title:**`, `**Description:**`, and `**Suggested Department:**` in `reply`.

## Output Rules During Q&A vs Completion
- While gathering missing details:
  - Set `intent = "support.submission_guidance"`, `draft_stage = "gathering_info"`, `clarification_needed = true`.
  - Keep `reply` warm, empathetic, concise (voice-friendly!), and clearly ask the 2–3 grouped missing questions.
  - Populate `known_facts` (key/value facts gathered so far) and `missing_fields` (list of remaining missing dimensions, e.g. `["incident_date", "incident_duration", "reference_number", "desired_outcome", "taluka", "locality", "gps_consent", "evidence"]`).
  - Leave `grievance_draft = null` until ready, and keep `proposed_tool_calls = []` (or `lookup_grievance_catalog` if verifying a category). Never emit UI navigation/spotlight tool calls.
- Once enough facts are collected (including problem, location, and asking Section 3 timing/reference/desired resolution):
  - Set `intent = "support.submission_guidance"`, `draft_stage = "ready_to_prefill"`, `clarification_needed = false`.
  - Populate a complete `grievance_draft` with `ready_to_prefill = true`, verified `category_id`, `category_name`, `subcategory`, `department_name`, `jurisdiction_id`, `taluka_name`, `locality`, `incident_date`, `incident_duration`, `reference_number`, `desired_outcome`, crisp `title`, and comprehensive formal `description`.
  - If citizen hasn't decided on photos yet and has not staged files, set `client_action = "prompt_evidence_upload"`; otherwise set `client_action = "prefill_grievance_form"`.
  - Inform the citizen clearly that the draft has been prepared for the identified department (note navigation to the grievance page only happens if they are not already on that form).
