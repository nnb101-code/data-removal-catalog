#!/usr/bin/env python3
"""
Builds catalog.json for the Data Removal app.

Inputs:
  sources/curated.json   hand-prepared sources (priority sites, channel, fields, notes)
  sources/laws.json      law profiles with request / follow-up / complaint templates
  sources/ca-registry.json optional: brokers registered with California (tools/import_ca_registry.py);
                         any broker the other inputs do not have becomes an email-only "listed" source
  sources/state-registries.json optional: brokers registered in Texas, Vermont or Oregon
                         (tools/import_state_registries.py); same rule, checked after California
  sources/overrides.json optional corrections by source id, applied last (for example a search address
                         checked on a phone: {"spokeo": {"searchUrl": "https://..."}}); null removes a field
  --optery PATH          data-brokers.json from github.com/optery/optery-data-brokers-directory
                         (people-search sites not in the curated list are added as "listed")
  --ddg DIR              broker definitions from DuckDuckGo's Personal Information Removal
                         (github.com/duckduckgo/Android, pir/pir-impl/src/main/assets/brokers, Apache 2.0):
                         search-address templates, opt-out pages, the fields each opt-out form asks for,
                         email confirmation and CAPTCHA flags. Sites it describes become "prepared".

Usage: python3 tools/build_catalog.py --optery data-brokers.json [--ddg DIR] --out catalog.json [--version N]
The output is deterministic for the same inputs and version, so the signature only changes when content does.
"""
import argparse
import json
import os
import re
import sys
import time
from urllib.parse import urlparse

SCHEMA_VERSION = 1
CHANNELS = {"email", "web_form", "guided", "phone_mail"}
FIELDS = {"full_name", "email", "phone", "address", "city_state", "birth_date", "birth_year", "profile_url", "id_document"}
# "unknown": nobody has looked yet. Never shown as "no verification needed".
VERIFICATIONS = {"none", "unknown", "email_link", "phone_code", "phone_call", "id_document"}
FLAGS = {"asks_birth_date", "captcha", "may_ask_id", "may_require_phone_call", "needs_account", "one_optout_per_email",
         "paid_access", "phone_code", "removal_via_parent", "search_from_ddg", "ca_registry", "state_registry",
         "one_optout_per_listing"}
# Variables and modifiers a search-address template may use (same syntax as DuckDuckGo's definitions).
SEARCH_VARS = {"firstName", "lastName", "middleName", "city", "state", "age"}
SEARCH_MODS = {"hyphenated", "upcase", "downcase", "capitalize", "stateFull", "ageRange", "defaultIfEmpty", "replaceWhitespace"}
TEMPLATE_PART = re.compile(r"\$\{([^}]+)\}")
CONFIDENCE = {"tested", "untested", "listed", "defunct"}
CATEGORIES = {"people_search", "marketing", "b2b", "phone_directory", "other"}


def domain(url):
    host = urlparse(url if "://" in url else "https://" + url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


# A real host name: letters, digits and hyphens in dot-separated labels, with a letter in the last one.
HOST = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]*[a-z][a-z0-9-]*$")
EMAIL = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")


def text(value):
    """A stripped string, or "" for null, numbers and other non-text values from an input file."""
    return value.strip() if isinstance(value, str) else ""


def https_url(value):
    """The address with an https scheme, or "" when it is not a plain address on a real host name.
    Only a scheme at the start changes: an "http://" later in the address (a query value) stays as it is."""
    url = text(value)
    if not url or any(ch.isspace() or ord(ch) < 32 for ch in url):
        return ""
    url = re.sub(r"^https?://", "https://", url, flags=re.IGNORECASE)
    if not url.startswith("https://"):
        return ""
    try:
        host = urlparse(url).hostname or ""
    except ValueError:  # for example a broken "[...]" address
        return ""
    return url if HOST.fullmatch(host) else ""


def clean_domain(value):
    """A registry entry's domain without "www." and stray separators ("a.com;"), or "" if it is not a host name."""
    d = text(value).lower()
    d = re.split(r"[\s;,/]+", d)[0].strip(".") if d else ""
    d = d[4:] if d.startswith("www.") else d
    return d if HOST.fullmatch(d) else ""


def clean_page(value):
    """A registry entry's privacy page as an https address, without a trailing ";" or ",", or None."""
    url = re.split(r"[\s;]+", text(value))[0].rstrip(",.") if text(value) else ""
    return https_url(url) or None


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def fail(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


# Values the app always has when it writes a letter. Any other value may be missing, and the app then
# drops the whole line that holds it, so such a value must sit on its own short "Label: {{value}}" line,
# never inside a sentence that would vanish with it.
ALWAYS_PRESENT = {"full_name", "source_name", "date", "source_website", "citation", "response_days"}
PLACEHOLDER = re.compile(r"\{\{([a-z_]+)\}\}")


def check_template_lines(law_id, kind, t):
    for p in PLACEHOLDER.findall(t["subject"]):
        if p not in ALWAYS_PRESENT:
            fail(f"law {law_id}: {kind} subject uses {p}, which may be missing")
    for line in t["body"].split("\n"):
        optional = [p for p in PLACEHOLDER.findall(line) if p not in ALWAYS_PRESENT]
        if not optional:
            continue
        rest = PLACEHOLDER.sub("", line).strip()
        if len(optional) > 1 or len(rest) > 40 or not (rest == "" or rest.endswith(":")):
            fail(f"law {law_id}: {kind} line must be 'Label: {{{{value}}}}': {line!r}")


def check_source(s):
    for key in ("id", "name", "website", "category", "channel", "requiredFields", "verification", "confidence"):
        if key not in s:
            fail(f"{s.get('id', '?')}: missing {key}")
    if s["channel"] not in CHANNELS:
        fail(f"{s['id']}: bad channel {s['channel']}")
    if s["category"] not in CATEGORIES:
        fail(f"{s['id']}: bad category {s['category']}")
    if s["verification"] not in VERIFICATIONS:
        fail(f"{s['id']}: bad verification {s['verification']}")
    if s["confidence"] not in CONFIDENCE:
        fail(f"{s['id']}: bad confidence {s['confidence']}")
    bad = set(s["requiredFields"]) - FIELDS
    if bad:
        fail(f"{s['id']}: unknown fields {sorted(bad)}")
    for key in ("website", "optOutUrl"):
        if s.get(key) and not https_url(s[key]):
            fail(f"{s['id']}: {key} must be a plain https address: {s[key]!r}")
    if s.get("searchUrl") and not s["searchUrl"].startswith("https://"):
        fail(f"{s['id']}: searchUrl must be https")
    if s.get("email") and not EMAIL.fullmatch(s["email"]):
        fail(f"{s['id']}: bad email address {s['email']!r}")
    bad_flags = set(s.get("flags", [])) - FLAGS
    if bad_flags:
        fail(f"{s['id']}: unknown flags {sorted(bad_flags)}")
    if s["confidence"] == "tested" and not s.get("testedOn"):
        fail(f"{s['id']}: a tested source needs testedOn (the date of the documented test)")
    if s["channel"] == "email" and not s.get("email"):
        fail(f"{s['id']}: email channel without an email address")
    if s["channel"] == "web_form" and not s.get("optOutUrl"):
        fail(f"{s['id']}: web_form channel without optOutUrl")
    for part in TEMPLATE_PART.findall(s.get("searchUrl", "")):
        var, *mods = part.split("|")
        if var not in SEARCH_VARS:
            fail(f"{s['id']}: searchUrl uses unknown variable {var}")
        for m in mods:
            if m.split(":")[0] not in SEARCH_MODS:
                fail(f"{s['id']}: searchUrl uses unknown modifier {m}")
        if "ageRange" in mods and not s.get("searchAgeRanges"):
            fail(f"{s['id']}: ageRange without searchAgeRanges")


# PeopleConnect (Intelius, TruthFinder, Instant Checkmate, US Search, ZabaSearch and their front-end sites)
# hides people through its Suppression Center, not through deletion. Its privacy center says that deleting
# your user data also deletes your suppressions and does not stop the sites from showing you (quoted by
# Mozilla Monitor's Intelius guide and by the Unbroker skill's field notes, 2026). So the app must never
# send a deletion email to a PeopleConnect address: such sources lose that address and point to the
# Suppression Center, where a person does the guided suppression (it asks for the date of birth).
PEOPLECONNECT_HOSTS = ("peopleconnect.us", "intelius.com", "truthfinder.com", "instantcheckmate.com")
PEOPLECONNECT_PORTAL = "https://suppression.peopleconnect.us/login"
PEOPLECONNECT_NOTE = ("Removal is the PeopleConnect Suppression Center (one suppression covers Intelius, TruthFinder, "
                      "Instant Checkmate, US Search, ZabaSearch and related sites). It asks for an email, then your date "
                      "of birth and name, then you pick your record and suppress it. Do not use 'Delete my user data': "
                      "PeopleConnect says deletion also removes your suppression and does not hide you. Keep the "
                      "suppression on file and re-check that it still says suppressed.")


def peopleconnect_host(value):
    """True for an address or email on a PeopleConnect domain (or one of its subdomains)."""
    v = text(value).lower()
    host = v.rsplit("@", 1)[1] if "@" in v and "://" not in v else domain(v)
    return any(host == h or host.endswith("." + h) for h in PEOPLECONNECT_HOSTS)


def apply_peopleconnect(s):
    """Points a PeopleConnect-family source to the Suppression Center and drops PeopleConnect deletion emails.
    Returns True when the source changed. A site's own non-PeopleConnect email is kept."""
    by_email = peopleconnect_host(s.get("email"))
    by_page = peopleconnect_host(s.get("optOutUrl")) or peopleconnect_host(s.get("website"))
    if not (by_email or by_page):
        return False
    if by_email:
        s.pop("email", None)
    s["optOutUrl"] = PEOPLECONNECT_PORTAL
    s["owner"] = "PeopleConnect"
    if domain(s["website"]) not in ("intelius.com", "peopleconnect.us"):
        s["flags"] = sorted(set(s.get("flags", [])) | {"removal_via_parent"})
    if s.get("email"):
        # The site's own (non-PeopleConnect) address stays for a general request; the notes name the
        # Suppression Center as the step that actually hides the person.
        s["channel"] = "email"
    else:
        # "guided": the app never fills the Suppression Center by itself (its first page has a consent box
        # that is the person's to tick); a person finishes it from Needs you.
        s["channel"] = "guided"
        s["verification"] = "email_link"
        s["flags"] = sorted(set(s.get("flags", [])) | {"asks_birth_date"})
    s["notes"] = PEOPLECONNECT_NOTE
    return True


def from_optery(entry):
    name = text(entry.get("title")) or text(entry.get("name"))
    website = text(entry.get("website")) or text(entry.get("url"))
    if website and not re.match(r"^https?://", website, re.IGNORECASE):
        website = "https://" + website
    website = https_url(website)
    # Checked before the channel is chosen, so a malformed value never leaves a channel without its address.
    opt_out = https_url(entry.get("opt_out_url"))
    email = text(entry.get("email"))
    email = email if EMAIL.fullmatch(email) else ""
    channel = "web_form" if opt_out else ("email" if email else "guided")
    s = {
        "id": slug(domain(website) or name),
        "name": name,
        "website": website,
        "category": "people_search",
        "channel": channel,
        "requiredFields": ["full_name"],
        "verification": "unknown",
        "confidence": "listed",
    }
    if opt_out:
        s["optOutUrl"] = opt_out
    if email:
        s["email"] = email
    return s


DDG_FIELDS = {
    "email": "email", "profileUrl": "profile_url", "fullName": "full_name", "firstName": "full_name",
    "lastName": "full_name", "middleName": "full_name", "city": "city_state", "state": "city_state",
    "fullState": "city_state", "age": "birth_year", "birthYear": "birth_year",
}


def load_ddg(folder):
    """Reads DuckDuckGo's broker definitions into {domain: facts}."""
    import glob
    import os
    out = {}
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        d = json.load(open(path, encoding="utf-8"))
        if not isinstance(d, dict):
            continue
        dom = domain(text(d.get("url")))
        if not dom:
            continue
        facts = {"name": d.get("name") or dom, "domain": dom, "optOutUrl": d.get("optOutUrl"), "parent": d.get("parent"),
                 "fields": set(), "verification": "unknown", "flags": set(), "searchUrl": None, "ageRanges": None, "viaParent": False}
        for step in d.get("steps", []):
            actions = step.get("actions", [])
            if step.get("stepType") == "scan":
                for a in actions:
                    url = a.get("url", "")
                    if a.get("actionType") == "navigate" and "${" in url and url.startswith("https://") and facts["searchUrl"] is None:
                        facts["searchUrl"] = url
                        facts["ageRanges"] = a.get("ageRange")
            elif step.get("stepType") == "optOut":
                if step.get("optOutType") == "parentSiteOptOut":
                    facts["viaParent"] = True
                kinds = {a.get("actionType") for a in actions}
                # "getEmailData" reads a token or code from the site's email, so it is an email check too.
                if kinds & {"emailConfirmation", "getEmailData"}:
                    facts["verification"] = "email_link"
                # Only when no other opt-out step has said anything: a later step never undoes an email check.
                elif actions and facts["verification"] == "unknown":
                    facts["verification"] = "none"
                if "getCaptchaInfo" in kinds or "solveCaptcha" in kinds:
                    facts["flags"].add("captcha")
                for a in actions:
                    for e in a.get("elements") or []:
                        f = DDG_FIELDS.get(e.get("type"))
                        if f:
                            facts["fields"].add(f)
        # Templates with variables this app does not know are left out rather than half-filled.
        if facts["searchUrl"]:
            for part in TEMPLATE_PART.findall(facts["searchUrl"]):
                var, *mods = part.split("|")
                bad_mod = any(m.split(":")[0] not in SEARCH_MODS for m in mods)
                # An age range needs the site's list of ranges; without it the address can't be filled.
                if var not in SEARCH_VARS or bad_mod or ("ageRange" in mods and not facts["ageRanges"]):
                    facts["searchUrl"] = None
                    facts["ageRanges"] = None
                    break
        out[dom] = facts
    return out


def apply_ddg(s, facts, ddg, prepared):
    """Adds DuckDuckGo's facts to a source. Curated sources keep their own channel, fields and notes."""
    if facts["searchUrl"]:
        s["searchUrl"] = facts["searchUrl"]
        if facts["ageRanges"]:
            s["searchAgeRanges"] = facts["ageRanges"]
        s["flags"] = sorted(set(s.get("flags", [])) | {"search_from_ddg"})
    if not prepared:
        return
    opt_out = facts["optOutUrl"]
    parent = ddg.get(domain(facts["parent"] or "")) if facts["viaParent"] else None
    if parent:
        opt_out = parent["optOutUrl"] or opt_out
    # Nothing to open: the source stays as it was, with no owner or "via parent" note that points nowhere.
    if not isinstance(opt_out, str) or not opt_out.startswith("https://") or not https_url(opt_out):
        return
    if parent:
        s["owner"] = parent["name"]
        s["flags"] = sorted(set(s.get("flags", [])) | {"removal_via_parent"})
        # DuckDuckGo sends this site's opt-out to the parent; that it really removes the listing here is
        # not proven until a re-check shows it, so the note says "offered", not "covers".
        s["notes"] = f"Opt-out is offered through {parent['name']} ({parent['domain']}). Whether that also removes the listing on this site is not verified yet: re-check this site after."
        fields, verification, flags = parent["fields"], parent["verification"], parent["flags"]
    else:
        fields, verification, flags = facts["fields"], facts["verification"], facts["flags"]
    s["channel"] = "web_form"
    s["optOutUrl"] = opt_out
    s["requiredFields"] = sorted(fields or {"full_name"})
    s["verification"] = verification
    s["flags"] = sorted(set(s.get("flags", [])) | flags)
    s["confidence"] = "untested"


def next_version(requested, previous_path="catalog.json"):
    """Strictly increasing, so two publishes in the same second still get different numbers."""
    try:
        previous = json.load(open(previous_path, encoding="utf-8")).get("version") or 0
        previous = previous if isinstance(previous, int) else 0
    except (OSError, ValueError, AttributeError):
        previous = 0
    return requested if requested > previous else previous + 1


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--optery", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--ddg")
    p.add_argument("--version", type=int, default=None)
    a = p.parse_args()
    if a.version is None:
        a.version = next_version(int(time.strftime("%Y%m%d%H%M%S", time.gmtime())))
    ddg = load_ddg(a.ddg) if a.ddg else {}

    curated = json.load(open("sources/curated.json", encoding="utf-8"))
    laws = json.load(open("sources/laws.json", encoding="utf-8"))
    optery = json.load(open(a.optery, encoding="utf-8"))
    # A broken or moved upstream must never publish a shrunken catalog with a valid signature.
    if not isinstance(optery, list) or sum(1 for e in optery if isinstance(e, dict) and e.get("type") == "People Search Site") < 100:
        fail(f"{a.optery}: fewer than 100 people-search sites; the Optery file looks broken")
    if a.ddg and len(ddg) < 20:
        fail(f"{a.ddg}: only {len(ddg)} DuckDuckGo broker definitions; the folder looks moved or empty")

    sources = []
    seen_ids, seen_domains = set(), set()
    for s in curated:
        s = dict(s)
        s.setdefault("confidence", "untested")
        s.setdefault("relistDays", 90)
        f = ddg.get(domain(s["website"]))
        if f:
            apply_ddg(s, f, ddg, prepared=False)
        check_source(s)
        if s["id"] in seen_ids:
            fail(f"duplicate id {s['id']}")
        seen_ids.add(s["id"])
        seen_domains.add(domain(s["website"]))
        sources.append(s)

    added = 0
    for entry in sorted(optery, key=lambda e: (e.get("title") or e.get("name") or "").lower()):
        if entry.get("type") != "People Search Site" or not (entry.get("website") or entry.get("url")):
            continue
        s = from_optery(entry)
        d = domain(s["website"])
        if not s["id"] or not s["website"].startswith("https://") or d in seen_domains or s["id"] in seen_ids:
            continue
        s["relistDays"] = 90
        if d in ddg:
            apply_ddg(s, ddg[d], ddg, prepared=True)
        check_source(s)
        seen_ids.add(s["id"])
        seen_domains.add(d)
        sources.append(s)
        added += 1

    # Sites DuckDuckGo describes that neither list has yet.
    ddg_added = 0
    for d, f in sorted(ddg.items()):
        if d in seen_domains:
            continue
        s = {"id": slug(d), "name": f["name"], "website": "https://" + d, "category": "people_search", "channel": "guided",
             "requiredFields": ["full_name"], "verification": "unknown", "confidence": "listed", "relistDays": 90}
        apply_ddg(s, f, ddg, prepared=True)
        if s["id"] in seen_ids or (s["channel"] == "guided" and "searchUrl" not in s):
            continue
        check_source(s)
        seen_ids.add(s["id"])
        seen_domains.add(d)
        sources.append(s)
        ddg_added += 1

    # Brokers registered with California that no other input has: a general deletion email to their
    # official contact address (nothing to search). Same domain or same email as a known site = skipped.
    try:
        registry = json.load(open("sources/ca-registry.json", encoding="utf-8")).get("brokers", [])
    except FileNotFoundError:
        registry = []
    known_emails = {x["email"].lower() for x in sources if x.get("email")}
    ca_added = 0
    for b in registry:
        # Cleaned here too, so a registry file written by an older importer ("intelius.com;") can't add a
        # broken address or a second copy of a site the catalog already has.
        d, email, page = clean_domain(b.get("domain")), text(b.get("email")), clean_page(b.get("privacyPage"))
        sid = slug(d)
        if not d or not EMAIL.fullmatch(email) or d in seen_domains or sid in seen_ids or email.lower() in known_emails:
            continue
        s = {"id": sid, "name": text(b.get("name")) or d, "website": "https://" + d, "category": "other", "channel": "email",
             "email": email, "requiredFields": ["full_name"], "verification": "unknown", "confidence": "listed",
             "relistDays": 90, "flags": ["ca_registry"]}
        if page:
            s["notes"] = f"Registered data broker (California Data Broker Registry). Privacy rights page: {page}"
        else:
            s["notes"] = "Registered data broker (California Data Broker Registry)."
        check_source(s)
        seen_ids.add(sid)
        seen_domains.add(d)
        known_emails.add(email.lower())
        sources.append(s)
        ca_added += 1

    # Brokers registered in Texas, Vermont or Oregon that no input above has (tools/import_state_registries.py):
    # the same general deletion email. Same domain or same email as a known site = skipped.
    try:
        state_reg = json.load(open("sources/state-registries.json", encoding="utf-8")).get("brokers", [])
    except FileNotFoundError:
        state_reg = []
    state_names = {"TX": "Texas", "VT": "Vermont", "OR": "Oregon"}
    st_added = 0
    for b in state_reg:
        d, email, page = clean_domain(b.get("domain")), text(b.get("email")), clean_page(b.get("privacyPage"))
        sid = slug(d)
        if not d or not EMAIL.fullmatch(email) or d in seen_domains or sid in seen_ids or email.lower() in known_emails:
            continue
        where = ", ".join(state_names.get(x, x) for x in b.get("states", []))
        s = {"id": sid, "name": text(b.get("name")) or d, "website": "https://" + d, "category": "other", "channel": "email",
             "email": email, "requiredFields": ["full_name"], "verification": "unknown", "confidence": "listed",
             "relistDays": 90, "flags": ["state_registry"]}
        s["notes"] = f"Registered data broker ({where} data broker {'registries' if ',' in where else 'registry'})."
        if page:
            s["notes"] += f" Opt-out page: {page}"
        check_source(s)
        seen_ids.add(sid)
        seen_domains.add(d)
        known_emails.add(email.lower())
        sources.append(s)
        st_added += 1

    # PeopleConnect family: suppression, never a deletion email (see apply_peopleconnect).
    pc_changed = 0
    for x in sources:
        if apply_peopleconnect(x):
            check_source(x)
            pc_changed += 1

    # Corrections found by testing on a real phone win over every other input.
    try:
        overrides = json.load(open("sources/overrides.json", encoding="utf-8"))
    except FileNotFoundError:
        overrides = {}
    by_id = {x["id"]: x for x in sources}
    for sid, changes in overrides.items():
        if sid not in by_id:
            fail(f"overrides.json: unknown source {sid}")
        for k, v in changes.items():
            if v is None:
                by_id[sid].pop(k, None)
            else:
                by_id[sid][k] = v
        check_source(by_id[sid])
    # An override may change an id; two sources with one id would confuse the app.
    if len({x["id"] for x in sources}) != len(sources):
        fail("overrides.json: two sources now share one id")

    for law in laws:
        if not 7 <= law["responseDays"] <= 365:
            fail(f"law {law['id']}: responseDays must be 7..365")
        for kind in ("request", "followUp", "complaint"):
            t = law["templates"][kind]
            if not t["subject"] or not t["body"]:
                fail(f"law {law['id']}: empty {kind} template")
            check_template_lines(law["id"], kind, t)
    if not any(l["id"] == "GENERIC" for l in laws):
        fail("GENERIC law profile is required")

    catalog = {
        "schemaVersion": SCHEMA_VERSION,
        "version": a.version,
        "attribution": [
            "Optery Data Brokers Directory — https://github.com/optery/optery-data-brokers-directory (CC BY-NC-SA 4.0)",
            "Big Ass Data Broker Opt-Out List (BADBOOL) — https://github.com/yaelwrites/Big-Ass-Data-Broker-Opt-Out-List (CC BY-NC-SA)",
        ] + (["California Data Broker Registry (CalPrivacy, public data) — https://cppa.ca.gov/data_broker_registry/ (broker names, websites, contact emails)"] if ca_added else []) + (["Texas, Vermont and Oregon data broker registries, merged by Privacy Rights Clearinghouse — https://privacyrights.org/data-brokers (CC BY-NC-SA 4.0; broker names, websites, contact emails)"] if st_added else []) + (["DuckDuckGo Personal Information Removal broker definitions — https://github.com/duckduckgo/Android (Apache License 2.0; search addresses, opt-out pages and form fields, adapted)"] if ddg else []),
        "laws": laws,
        "sources": sources,
    }
    # Written next to the old file first and then swapped in, so a crash never leaves half a catalog.
    tmp = a.out + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(catalog, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, a.out)
    prepared = sum(1 for x in sources if x["confidence"] in ("untested", "tested"))
    searchable = sum(1 for x in sources if "${" in x.get("searchUrl", ""))
    print(f"catalog v{a.version}: {len(curated)} curated + {added} from Optery + {ddg_added} from DuckDuckGo + {ca_added} from the California registry + {st_added} from the TX/VT/OR registries = {len(sources)} sources; "
          f"{prepared} prepared, {searchable} with a direct search address; {len(laws)} law profiles; {pc_changed} PeopleConnect-family sources set to the Suppression Center")


if __name__ == "__main__":
    main()
