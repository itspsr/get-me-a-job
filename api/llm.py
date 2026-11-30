import json
import os
from openai import AsyncOpenAI
from . import prompts
from .schemas import Draft, Profile, ResumeInput, Targets, WriterInput


async def structured(prompt, data, schema):
    async with AsyncOpenAI(timeout=30, max_retries=1) as client:
        response = await client.responses.parse(
            model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
            input=[{"role": "system", "content": prompt}, {"role": "user", "content": data.model_dump_json()}],
            text_format=schema,
            store=False,
        )
    if response.output_parsed is None:
        raise ValueError("No structured response")
    return response.output_parsed


async def parse(text):
    return await structured(prompts.PARSER, ResumeInput(text=text), Profile)


async def match(profile):
    redacted = profile.model_copy(update={"name": "", "phone": "", "email": "", "links": []})
    result = await structured(prompts.MATCHER, redacted, Targets)
    return Targets(roles=result.roles[:10])


async def write(profile, job):
    redacted = profile.model_copy(update={"phone": "", "email": "", "links": []})
    draft = await structured(prompts.WRITER, WriterInput(profile=redacted, job=job), Draft)
    facts = json.dumps(list(redacted.model_dump().values()), ensure_ascii=False).casefold()
    if not draft.evidence or any(not evidence.strip() or evidence.casefold() not in facts for evidence in draft.evidence):
        raise ValueError("Reviewable evidence is missing.")
    return draft
