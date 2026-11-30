import asyncio
from html import unescape
import os
import re
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from .schemas import Job, HuntOutput, ValidationOutput

BOT = "GetMeAJob/1.0"
ATS = {"job-boards.greenhouse.io", "boards.greenhouse.io", "jobs.lever.co", "jobs.eu.lever.co"}
CLOSED = re.compile(r"job (?:is )?(?:no longer available|has expired|has been closed|not found)|no longer accepting applications|this posting is closed", re.I)
ENTRY = re.compile(r"\b(?:junior|graduate|entry.level|trainee|associate|apprentice|analyst i|engineer i|early career)\b", re.I)
SENIOR = re.compile(r"\b(?:senior|lead|staff|principal|manager|director|head of)\b", re.I)
MID = re.compile(r"\b(?:mid.level|intermediate|engineer ii|analyst ii)\b", re.I)
INTERN = re.compile(r"\bintern(?:ship)?\b", re.I)
SLUG = re.compile(r"[\w-]{1,80}", re.ASCII)


def settings(name):
    return [value.strip() for value in os.getenv(name, "").split(",") if value.strip()]


def allowed(url):
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        hosts = ATS | set(settings("COMPANY_APPLY_HOSTS"))
        return parsed.scheme == "https" and host in hosts and parsed.port in (None, 443) and not parsed.username and not parsed.password
    except ValueError:
        return False


def plain(content, limit=4500):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", unescape(str(content or ""))))[:limit]


def make(source, title, company, location, url, description="", remote=False, onsite=False, salary=None, currency=None):
    title, location = str(title or "")[:200], str(location or "")[:200]
    remote = bool(remote or re.search(r"\bremote\b", location, re.I))
    seniority = "senior" if SENIOR.search(title) else "internship" if INTERN.search(title) else "entry" if ENTRY.search(title) else "mid" if MID.search(title) else "unknown"
    return Job(title=title, company=str(company or "")[:120], location=location, url=str(url or "")[:1500],
               description=plain(description), source=source, remote=remote, onsite=bool(onsite or re.search(r"\bon[- ]site\b", location, re.I)),
               salary=int(salary) if isinstance(salary, (int, float)) and 0 <= salary <= 100_000_000 else None,
               currency=currency, seniority=seniority, score=0)


async def request(client, url, **kwargs):
    response = await client.get(url, **kwargs)
    response.raise_for_status()
    return response.json()


async def greenhouse(client, board):
    r = await request(client, f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs", params={"content": "true"})
    jobs = []
    for item in r["jobs"][:800]:
        url = item.get("absolute_url", "")
        if not allowed(url) and isinstance(item.get("id"), int):
            url = f"https://job-boards.greenhouse.io/{board}/jobs/{item['id']}"
        jobs.append(make("Greenhouse", item.get("title"), board, (item.get("location") or {}).get("name"), url, item.get("content")))
    return jobs


async def lever(client, board):
    r = await request(client, f"https://api.lever.co/v0/postings/{board}", params={"mode": "json", "limit": 100})
    return [make("Lever", j.get("text"), board, (j.get("categories") or {}).get("location"), j.get("applyUrl") or j.get("hostedUrl"),
                 j.get("descriptionPlain"), j.get("workplaceType") == "remote", j.get("workplaceType") == "onsite") for j in r]


async def remotive(client, term):
    r = await request(client, "https://remotive.com/api/remote-jobs", params={"search": term, "limit": 25})
    return [make("Remotive", j.get("title"), j.get("company_name"), j.get("candidate_required_location"),
                 j.get("apply_url") or j.get("url"), j.get("description"), True) for j in r["jobs"]]


async def adzuna(client, term, location):
    country = os.getenv("ADZUNA_COUNTRY", "in")
    if not re.fullmatch(r"[a-z]{2}", country):
        raise ValueError("Invalid country")
    r = await request(client, f"https://api.adzuna.com/v1/api/jobs/{country}/search/1", params={
        "app_id": os.environ["ADZUNA_ID"], "app_key": os.environ["ADZUNA_KEY"], "what": term, "where": location,
        "results_per_page": 25})
    currency = {"in": "INR", "us": "USD", "gb": "GBP", "ca": "CAD", "au": "AUD", "de": "EUR", "fr": "EUR"}.get(country)
    return [make("Adzuna", j.get("title"), (j.get("company") or {}).get("display_name"),
                 (j.get("location") or {}).get("display_name"), j.get("redirect_url"), j.get("description"),
                 salary=j.get("salary_min") if str(j.get("salary_is_predicted")) == "0" else None, currency=currency)
            for j in r["results"]]


async def jsearch(client, term, location):
    r = await request(client, "https://jsearch.p.rapidapi.com/search", headers={
        "x-rapidapi-key": os.environ["RAPIDAPI_KEY"], "x-rapidapi-host": "jsearch.p.rapidapi.com"},
        params={"query": (term + " " + location).strip(), "num_pages": 1})
    return [make("JSearch", j.get("job_title"), j.get("employer_name"), j.get("job_location"), j.get("job_apply_link"),
                 j.get("job_description"), j.get("job_is_remote"), salary=j.get("job_min_salary") if j.get("job_salary_period") == "YEAR" else None,
                 currency=j.get("job_salary_currency")) for j in r["data"]]


def words(value):
    return set(re.findall(r"[a-z0-9+#.]+", value.casefold())) - {"and", "or", "the", "of", "a", "in", "for", "at"}


def rank(job, targets):
    title = words(job.title)
    desc = words(job.description)
    scores = []
    for role in targets.roles:
        target = words(role.title)
        keys = words(" ".join(role.keywords))
        title_overlap = len(title & target) / max(1, len(target))
        skill_overlap = len((title | desc) & keys) / max(1, len(keys))
        seniority = 10 if job.seniority == role.seniority else 0
        scores.append(round(70 * title_overlap + 20 * skill_overlap + seniority))
    return max(scores, default=0)


def qualifies(job, filters):
    return (
        bool(job.title and job.url)
        and (not filters.location or filters.location.casefold() in job.location.casefold())
        and (filters.remote != "remote" or job.remote)
        and (filters.remote != "onsite" or job.onsite)
        and (filters.seniority == "any" or filters.seniority == job.seniority)
        and (not filters.fresher or job.seniority in {"entry", "internship"})
        and (not filters.min_salary or (job.currency == filters.currency and (job.salary or 0) >= filters.min_salary))
    )


async def hunt(client, targets, filters):
    terms = list(dict.fromkeys(role.title for role in targets.roles if role.title.strip()))[:3] or ["entry level"]
    calls = [("Greenhouse / " + b, greenhouse(client, b)) for b in settings("GREENHOUSE_BOARDS")[:8] if SLUG.fullmatch(b)]
    calls += [("Lever / " + b, lever(client, b)) for b in settings("LEVER_BOARDS")[:8] if SLUG.fullmatch(b)]
    if os.getenv("REMOTIVE_ENABLED") == "1":
        calls.append(("Remotive", remotive(client, terms[0])))
    if os.getenv("ADZUNA_ID") and os.getenv("ADZUNA_KEY"):
        calls.extend(("Adzuna / " + term, adzuna(client, term, filters.location)) for term in terms)
    if os.getenv("RAPIDAPI_KEY"):
        calls.extend(("JSearch / " + term, jsearch(client, term, filters.location)) for term in terms)
    results = await asyncio.gather(*(call for _, call in calls), return_exceptions=True)
    unique = {}
    seen_urls = set()
    sources = {}
    for (name, _), result in zip(calls, results):
        if isinstance(result, BaseException):
            sources[name] = "Unavailable"
            continue
        sources[name] = f"{len(result)} fetched"
        for job in result:
            if not qualifies(job, filters) or job.url in seen_urls:
                continue
            key = (job.title.casefold(), job.company.casefold(), job.location.casefold())
            scored = job.model_copy(update={"score": rank(job, targets)})
            old = unique.get(key)
            if scored.score >= 15 and (old is None or (allowed(scored.url) and not allowed(old.url))):
                unique[key] = scored
                seen_urls.add(job.url)
    return HuntOutput(jobs=sorted(unique.values(), key=lambda j: -j.score)[:24], sources=sources)


async def bounded_page(client, url, limit):
    async with client.stream("GET", url, follow_redirects=False) as response:
        payload = bytearray()
        if response.status_code == 200:
            async for chunk in response.aiter_bytes(chunk_size=8192):
                remaining = limit - len(payload)
                payload.extend(chunk[:remaining])
                if len(payload) >= limit:
                    break
        return response.status_code, response.headers, payload.decode("utf-8", "replace")


async def validate(client, candidates):
    robots = {}
    limiter = asyncio.Semaphore(5)

    async def robots_allow(url):
        base = "https://" + urlsplit(url).hostname
        if base not in robots:
            robots[base] = asyncio.create_task(bounded_page(client, base + "/robots.txt", 65_536))
        status, _, body = await robots[base]
        if status == 404:
            return True
        if status != 200 or "<html" in body.casefold()[:300]:
            return False
        parser = RobotFileParser()
        parser.parse(body.splitlines())
        return parser.can_fetch("GetMeAJob", url)

    async def check(job):
        async with limiter:
            url = job.url
            for _ in range(4):
                try:
                    if not allowed(url) or not await robots_allow(url):
                        return None
                    status, headers, body = await bounded_page(client, url, 450_000)
                    if status in {301, 302, 303, 307, 308} and "location" in headers:
                        url = urljoin(url, headers["location"])
                        continue
                    if status != 200 or "text/html" not in headers.get("content-type", "") or CLOSED.search(plain(body, 450_000)):
                        return None
                    # A generic homepage or auth screen is not a verified apply destination.
                    host = urlsplit(url).hostname
                    path = urlsplit(url).path
                    if host in {"job-boards.greenhouse.io", "boards.greenhouse.io"}:
                        direct = bool(re.search(r"/jobs/\d+/?$", path))
                    elif host in {"jobs.lever.co", "jobs.eu.lever.co"}:
                        direct = bool(re.search(r"/[a-f0-9-]{36}(?:/apply)?/?$", path))
                    else:
                        direct = bool(re.search(r"\b(?:apply|application)\b", plain(body, 450_000), re.I) and path not in ("", "/"))
                    return job.model_copy(update={"url": url}) if direct else None
                except (httpx.HTTPError, ValueError):
                    return None
            return None

    checked = await asyncio.gather(*(check(job) for job in candidates))
    kept = list({job.url: job for job in reversed(checked) if job is not None}.values())[::-1]
    return ValidationOutput(jobs=kept, rejected=len(candidates) - len(kept))
