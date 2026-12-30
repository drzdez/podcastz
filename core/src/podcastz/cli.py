"""podcastz command line.

Projects
  podcastz new <folder|slug> [--language cs] [--model M] [--title T]
  podcastz state <project> [stage] [-m message]
  podcastz check <project>                 validate scripts before audio (exit 1 on errors)
  podcastz source list|add|set|read <project> ...   curated sources (sources/index.json)
  podcastz source set <project> <id> --summary T [--topics "a, b"] | source index <project>   sources/index.md: where to find what
  podcastz note list|index <project> | add <project> --kind decision --title T --text T   what the AI session should remember
  podcastz storage status|push|version <project> [--name v2] [-m message]   where it is kept; save to git, tag a version
Audio
  podcastz languages | quote --language cs --hours 1
  podcastz estimate <project> [-e 01 02]   characters, minutes, cost (total / still to generate)
  podcastz voices [--provider openai|elevenlabs] [--language cs]
  podcastz voice-example <project> <voice> [--model M] [--record]   (a recorded line, or a short paid example)
  podcastz rate-voice <provider> <voice> [--stars 0-3] [--note TEXT] [--gender female|male|neutral]
  podcastz configure <project> [--model M] [--voice SPEAKER=V] [--episode-voice 01:SPEAKER=V] [--dry-run]
  podcastz sample <project> [-e 01] [--chars 1500] [--model M --voice SPEAKER=V] [--yes]
  podcastz build <project> [-e 01] [--dry-run] [--yes]
  podcastz verify <project> [-e 01] [--all] [--yes]   find lines where the voice left out words (local, free)
  podcastz redo <project> -e 01 --line 5 | --faulty [--yes]   generate single lines again (paid)
  podcastz mix <project> [-e 01] [--out DIR] | publish <project> | prune <project> [--yes]
  podcastz pack <project> [-e 01] [--out FILE]   one ZIP with the episodes, their text and chapters for the phone app
  podcastz look <project> [--description T] [--icon E] [--cover THEME|FILE] | look --themes   how it looks in lists
  podcastz phone config|status|save|on|off   folder for the phone app, updated after each generation
  podcastz recordings status|backup|restore <project>   second copy of the recordings (folder or S3 storage)
  podcastz recordings config [--folder DIR | --s3 --bucket B ... | --together | --none] | set-keys | delete-keys | test
  podcastz key status | set <provider> | delete <provider> | test <provider>
Workspace, app and AI session
  podcastz workspace init <dir> [--marketplace drzdez/podcastz|<path>] | workspace status
  podcastz workspace git <dir> [--remote URL] | workspace place <dir>   repository for texts and sources; where a folder is kept
  podcastz request list | add --text T [--project P] | done <id> [-m result]
  podcastz app status | notify <message> [--project P]
  podcastz hook <session-start|prompt|stop|session-end>   (called by the plugin hooks, JSON on stdin)

A project is a folder path, a slug in the current workspace, or a slug under $PODCASTZ_HOME (~/Podcasts).
`podcastz --json <command>` prints machine-readable output (JSON lines for build) for the app.
"""
import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys

from . import PodcastzError, __version__, look, my_voices, notes, package, phone, recordings, secrets_store, sources, storage, verify, voice_examples, voices
from . import workspace as wsmod
from .audio import ENCODING, duration, mix, mix_episode, segments_sha
from .check import check_project
from .pricing import LANGS, PRICING, chars_per_hour, cost, cost_per_hour, fmt_hours, provider, quote, rate_label
from .project import STAGES, Project, create, data_home, done, load_json, save_json
from .tts import AccountError, add_missing, generate, list_voices, regenerate

JSON = False
SAMPLE_CHARS = 1500


def out(obj):
    """One JSON object per line in --json mode."""
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def say(text, obj=None):
    if JSON:
        if obj is not None:
            out(obj)
    else:
        print(text, flush=True)


def confirm(question, yes):
    if yes:
        return True
    if JSON or not sys.stdin.isatty():
        raise PodcastzError(question + ' - non-interactive, rerun with --yes')
    return input(question + ' [y/N] ').strip().lower() in ('y', 'yes', 'a', 'ano')


def emit(kind, project=None, message=None, **extra):
    """Tell the app about a change, if we are inside a workspace."""
    ws = wsmod.find(project.dir if isinstance(project, Project) else None)
    if ws:
        ws.emit(kind, message=message, project=project.slug if isinstance(project, Project) else project, **extra)


# ---------- prices ----------

def cmd_languages(a):
    if JSON:
        out({'languages': LANGS, 'models': PRICING['models'], 'as_of': PRICING['as_of'],
             'usd_per_hour': {m: {c: round(cost_per_hour(m, c), 2) for c in LANGS} for m in PRICING['models']}})
        return
    print('Audio languages (characters per audio hour):')
    for code, L in LANGS.items():
        basis = 'measured' if L['basis'].startswith('measured') else 'estimated'
        print(f'  {code:4}{L["name"]:24}{L["chars_per_hour"]:>8,}  {basis}')
    print(f'\nCost per audio hour, USD (prices as of {PRICING["as_of"]}):')
    print(f'  {"model":24}{"provider":12}' + ''.join(f'{c:>8}' for c in LANGS) + '  rate')
    for m, info in PRICING['models'].items():
        row = ''.join(f'{cost_per_hour(m, c):>8.2f}' for c in LANGS)
        print(f'  {m:24}{info["provider"]:12}{row}  {rate_label(m)}')


def cmd_quote(a):
    q = quote(a.language, a.model or PRICING['default_model'], a.hours)
    say(f'{q["hours"]:g} h in {LANGS[q["language"]]["name"]} with {q["model"]}: '
        f'~{q["chars"]:,} chars ~ ${q["usd"]:.2f} (${q["usd_per_hour"]:.2f}/h)', q)


# ---------- projects ----------

def cmd_new(a):
    if os.sep in a.folder or '/' in a.folder:
        path = a.folder
    else:
        ws = wsmod.find()
        path = os.path.join(ws.projects_dir if ws else data_home(), a.folder)
    speakers = [s.strip().upper() for s in a.speakers.split(',') if s.strip()] if a.speakers else None
    p = create(path, title=a.title, language_code=a.language, model=a.model, **({'speakers': speakers} if speakers else {}))
    ws = wsmod.find(p.dir)
    if ws and ws.project_of(p.dir) == p.slug:
        ws.enable_plugin(p.slug)
    emit('project', p, 'created')
    say(f'Created {p.dir}\nNext: start your AI session in that folder and run /podcastz:prepare '
        f'(or ask it to follow AGENTS.md).', {'project': p.slug, 'dir': p.dir})


def cmd_state(a):
    p = Project(a.project)
    if a.stage or a.message is not None:
        s = p.set_state(a.stage, a.message)
        emit('state', p, s.get('message'), stage=s.get('stage'))
    else:
        s = p.state()
    say(f'{s.get("stage")}: {s.get("message", "")}  ({s.get("updated", "-")})', s)


def cmd_check(a):
    issues = check_project(a.project)
    errors = sum(1 for i in issues if i.level == 'error')
    if JSON:
        out({'errors': errors, 'warnings': len(issues) - errors,
             'issues': [i.__dict__ for i in issues]})
    else:
        for i in issues:
            print(i)
        print(f'{errors} errors, {len(issues) - errors} warnings')
    return 1 if errors else 0


def episode_view(p, md):
    """One episode for reading and listening: chapters, replicas, and the MP3 with replica and chapter
    times when the timing manifest written by build/mix still matches the script."""
    text_file = p.path('text', md)
    lines = [{'index': i + 1, 'speaker': who, 'text': text} for i, (who, text) in enumerate(p.lines(md))]
    try:
        p.require_audio_config()
        known = verify.Results(p)
        for l, (_, text, _, seg) in zip(lines, p.plan(md)):
            l['generated'] = done(seg)
            l['usd'] = round(cost(len(text), p.tts['model'], p.lang), 4)
            r = known.get(seg)
            if r and r['missing']:
                l['missing'] = r['missing']
    except PodcastzError:
        pass  # audio is not set up yet: reading works without it
    chapters = [{'title': it['title'], 'first_line': it['next_line']}
                for it in p.outline(md) if it['type'] == 'chapter']
    view = {'episode': md[:-3], 'file': text_file, 'title': p.title(md), 'chapters': chapters,
            'lines': lines, 'audio': None}
    mp3 = p.path('audio', md[:-3] + '.mp3')
    if not os.path.isfile(mp3):
        return view
    audio = {'file': mp3, 'version': int(os.path.getmtime(mp3)), 'duration': None, 'timed': False,
             'changed_since': os.path.getmtime(text_file) > os.path.getmtime(mp3)}
    man_file = mp3[:-4] + '.json'
    man = load_json(man_file) if os.path.isfile(man_file) else None
    if man:
        audio['duration'] = man.get('duration')
        timed = man.get('lines') or []
        if len(timed) == len(lines) and all(t.get('speaker') == l['speaker'] for t, l in zip(timed, lines)):
            audio['timed'] = True
            for t, l in zip(timed, lines):
                l['start'], l['end'] = t['start'], t['end']
            for c in chapters:
                c['start'] = lines[c['first_line'] - 1]['start'] if c['first_line'] <= len(lines) else man.get('duration')
    view['audio'] = audio
    return view


def cmd_episodes(a):
    p = Project(a.project)
    eps = [episode_view(p, md) for md in p.episodes(a.episode)]
    if JSON:
        out({'project': p.slug, 'title': p.cfg.get('title'), 'episodes': eps})
        return
    for e in eps:
        au = e['audio']
        state = 'no audio' if not au else ('audio with timings' if au['timed'] else 'audio without matching timings')
        print(f'{e["episode"]}: {e["title"]} - {len(e["lines"])} lines, {len(e["chapters"])} chapters, {state}')


def cmd_source(a):
    p = Project(a.project)
    if a.action == 'list':
        items = sources.items(p, a.status)
        if JSON:
            out({'project': p.slug, 'dir': p.path('sources'), 'sources': [sources.with_local(p, s) for s in items],
                 'files': sources.files(p)})
            return
        for s in items:
            print(f'{s["id"]}  {s["status"]:9} {s["title"][:50]:50} {s.get("origin", "")}')
        print(f'{len(items)} sources')
    elif a.action == 'read':
        if not a.id:
            raise PodcastzError('source read needs a file name in sources/ or a source id')
        name = a.id
        match = next((s for s in sources.items(p) if s['id'] == a.id), None)
        if match and not match.get('file'):
            name, text = match['origin'], sources.read_origin(p, match)
        else:
            name = match['file'] if match else a.id
            text = sources.read_text(p, name)
        if JSON:
            out({'project': p.slug, 'file': name, 'text': text})
        else:
            sys.stdout.write(text)
    elif a.action == 'add':
        if not (a.title and a.origin):
            raise PodcastzError('source add needs --title and --origin')
        s = sources.add(p, a.title, a.origin, file=a.file, kind=a.kind, status=a.status or 'proposed',
                        by=a.by, note=a.note, original=a.original)
        if a.summary is not None or a.topics is not None:
            s = notes.describe(p, s['id'], a.summary, a.topics)
        notes.index_sources(p)
        emit('sources', p, f'{s["id"]} added: {s["title"]}')
        say(f'{s["id"]} {s["status"]}: {s["title"]}', s)
    elif a.action == 'index':
        r = notes.index_sources(p)
        say(f'sources/index.md: {r["sources"]} sources' + (f'; summary missing or outdated: {", ".join(r["to_summarise"])}'
                                                          if r['to_summarise'] else ''), r)
    else:
        if not a.id:
            raise PodcastzError('source set needs the source id')
        s = sources.set_status(p, a.id, a.status, a.note)
        if a.summary is not None or a.topics is not None:
            s = notes.describe(p, a.id, a.summary, a.topics)
        notes.index_sources(p)
        emit('sources', p, f'{s["id"]} {s["status"]}')
        say(f'{s["id"]} {s["status"]}: {s["title"]}', s)


def cmd_note(a):
    p = Project(a.project)
    if a.action == 'add':
        n = notes.add(p, a.title, a.text, a.kind)
        return say(f'notes/{n["file"]}', n)
    found = notes.index_notes(p) if a.action == 'index' else notes.items(p)
    if JSON:
        return out({'project': p.slug, 'notes': found})
    for n in found:
        print(f'{n["kind"]:14} {n["title"][:60]:60} notes/{n["file"]}')
    print(f'{len(found)} notes')


# ---------- audio ----------

def audio_minutes(p, md):
    """Length of an episode's MP3 in minutes: from its timing manifest, else measured with ffprobe;
    None when there is no audio or it cannot be measured (ffprobe missing)."""
    mp3 = p.path('audio', md[:-3] + '.mp3')
    if not os.path.isfile(mp3):
        return None
    man = mp3[:-4] + '.json'
    if os.path.isfile(man):
        d = load_json(man).get('duration')
        if d:
            return round(d / 60, 1)
    try:
        return round(duration(mp3) / 60, 1)
    except PodcastzError:
        return None


def audio_status(p, md, lines_new):
    """What the episode's audio needs: 'none' (no audio, lines to generate), 'mix' (all lines cached, the
    MP3 is missing or older than the script: assembling it again costs nothing), 'regenerate' (audio exists
    but changed lines must be generated), 'current' (audio matches the script).
    An MP3 with a variable bitrate (made before 0.1.11) is also 'mix': players cannot jump in it precisely."""
    mp3 = p.path('audio', md[:-3] + '.mp3')
    if not os.path.isfile(mp3):
        return 'none' if lines_new else 'mix'
    if lines_new:
        return 'regenerate'
    man = mp3[:-4] + '.json'
    made = load_json(man).get('production', {}) if os.path.isfile(man) else None
    plan = p.plan(md)
    if made is not None and (made.get('encoding') != ENCODING or made.get('segments_sha256', segments_sha(plan)) != segments_sha(plan)):
        return 'mix'  # also after switching back to another model or voice
    if any(os.path.getmtime(s) > os.path.getmtime(mp3) for *_, s in plan):
        return 'mix'  # a line was generated again
    return 'mix' if os.path.getmtime(p.path('text', md)) > os.path.getmtime(mp3) else 'current'


def cmd_estimate(a):
    p = Project(a.project)
    p.require_audio_config()
    model, cph = p.tts['model'], chars_per_hour(p.lang, p.tts['model'])
    known = verify.Results(p)
    rows = []
    for md in p.episodes(a.episode):
        plan = p.plan(md)
        chars = sum(len(t) for _, t, _, _ in plan)
        missing = [t for _, t, _, s in plan if not done(s)]
        new = sum(len(t) for t in missing)
        checks = [(t, known.get(s)) for _, t, _, s in plan if done(s)]
        faulty = [t for t, r in checks if r and r['missing']]
        rows.append({'episode': md[:-3], 'lines': len(plan), 'chars': chars, 'to_generate': new,
                     'lines_to_generate': len(missing), 'usd_to_generate': round(cost(new, model, p.lang), 2),
                     'status': audio_status(p, md, len(missing)),
                     'faulty': len(faulty), 'unchecked': sum(1 for _, r in checks if not r),
                     'faulty_chars': sum(len(t) for t in faulty),
                     'unchecked_chars': sum(len(t) for t, r in checks if not r),
                     'usd_faulty': cost(sum(len(t) for t in faulty), model, p.lang),
                     'est_min': round(chars / cph * 60, 1), 'audio_min': audio_minutes(p, md) or 0})
    tc, tn = sum(r['chars'] for r in rows), sum(r['to_generate'] for r in rows)
    ta = sum(r['audio_min'] for r in rows)
    tf, tu = sum(r.pop('faulty_chars') for r in rows), sum(r.pop('unchecked_chars') for r in rows)
    total = {'project': p.slug, 'title': p.cfg['title'], 'language': p.lang, 'model': model,
             'rate': rate_label(model), 'chars_per_hour': cph, 'episodes': rows, 'chars': tc, 'to_generate': tn,
             'est_hours': round(tc / cph, 3), 'usd_total': round(cost(tc, model, p.lang), 2),
             'usd_to_generate': round(cost(tn, model, p.lang), 2),
             'usd_per_hour': round(cost_per_hour(model, p.lang), 2), 'audio_min': round(ta, 1),
             'usd_complete_max': cost(complete_limit(tn, tf, tu), model, p.lang),
             'check_ready': verify.model_ready(), 'check_download': verify.MODEL_BYTES}
    if JSON:
        out(total)
        return
    print(f'{p.slug} - {p.cfg["title"]}  [{p.lang}, {model}, {rate_label(model)}, {cph:,} chars/h]')
    print(f'{"episode":42}{"lines":>6}{"chars":>8}{"to gen":>8}{"est min":>9}{"audio min":>10}')
    for r in rows:
        print(f'{r["episode"][:42]:42}{r["lines"]:>6}{r["chars"]:>8,}{r["to_generate"]:>8,}{r["est_min"]:>9.1f}'
              f'{(str(r["audio_min"]) if r["audio_min"] else "-"):>10}')
    print(f'{"TOTAL":42}{sum(r["lines"] for r in rows):>6}{tc:>8,}{tn:>8,}{tc / cph * 60:>9.1f}'
          f'{(f"{ta:.1f}" if ta else "-"):>10}')
    print(f'Estimated audio {fmt_hours(tc / cph)}; full cost ${total["usd_total"]:.2f}; '
          f'to generate now {tn:,} chars = ${total["usd_to_generate"]:.2f}; '
          f'rate ${total["usd_per_hour"]:.2f} per audio hour')
    if ta:
        print(f'Measured on existing audio: {tc / (ta / 60):,.0f} chars/hour')


def cmd_voices(a):
    found = my_voices.described(a.provider, list_voices(a.provider, a.language, a.prefer))
    if JSON:
        out({'provider': a.provider, 'voices': found})
        return
    for v in found:
        print(f'{v["id"]:24}  {v["name"][:40]:40}  {",".join(v["languages"]) or "-":12}  {v["gender"]:8} {"*" * v["stars"]:3}  {v["note"]}'.rstrip())


def cmd_voice_example(a):
    """A short example of a voice in the podcast's language; recorded (and paid) only with --record."""
    p = Project(a.project)
    if a.model:
        voices.choose(p.cfg, p.lang, a.model)
        p.use_config()
    p.require_audio_config()
    f = voice_examples.find(p, provider(p.tts['model']), a.voice)
    usd = voice_examples.price(p, p.tts['model'])
    paid = False
    if not f and a.record:
        if not confirm(f'Example of {a.voice}: ~ ${usd:.3f}. Generate?', a.yes):
            return
        f, paid = voice_examples.record(p, a.voice), True
    if JSON:
        out({'voice': a.voice, 'audio': voice_examples.as_uri(f) if f else None, 'usd': usd, 'recorded': paid})
    else:
        print(f or f'No example of {a.voice} yet; --record makes one for about ${usd:.3f}')


def cmd_rate_voice(a):
    """The user's own rating and note of a voice, kept on this computer for all podcasts."""
    mine = my_voices.save(a.provider, a.voice, a.stars, a.note, a.gender)
    say(f'{a.voice}: ' + (', '.join(f'{k} {v}' for k, v in mine.items()) or 'nothing noted'),
        {'provider': a.provider, 'voice': a.voice, 'mine': mine})


def _examples(p, models):
    """Voices that can be heard in the podcast's language at once, and the price of recording one more example."""
    return {'examples': {prov: voice_examples.available(p, prov) for prov in PRICING['providers']},
            'example_usd': {m['id']: voice_examples.price(p, m['id']) for m in models}}


def cmd_models(a):
    """Text-to-speech models the app offers: grouped by provider, with price per audio hour for the
    language, whether a key is available, and the provider's voices when they are fixed."""
    lang, p = a.language, Project(a.project) if a.project else None
    if p:
        lang = lang or p.lang
    models = []
    for mid, m in PRICING['models'].items():
        prov = m['provider']
        models.append({'id': mid, 'provider': prov, 'note': m.get('note', ''), 'rate': rate_label(mid),
                       'usd_per_hour': round(cost_per_hour(mid, lang), 2) if lang else None,
                       'instructions': bool(m.get('supports_instructions')),
                       'default': mid == PRICING['default_model'], 'ends': m.get('ends')})
    providers = {p: {'key': secrets_store.source(p), 'voices': info.get('voices') or None, 'voice_info': info.get('voice_info') or {},
                     'note': info.get('note', '')} for p, info in PRICING['providers'].items()}
    if JSON:
        out({'language': lang, 'prices_as_of': PRICING.get('as_of'), 'models': models, 'providers': providers,
             'my_voices': my_voices.load(), **(_examples(p, models) if p and p.lang and p.tts.get('model') else {})})
        return
    for m in models:
        key = 'key ok' if providers[m['provider']]['key'] else 'no key'
        price = f'${m["usd_per_hour"]:.2f}/h' if m['usd_per_hour'] is not None else m['rate']
        print(f'{m["id"]:24} {m["provider"]:11} {price:10} {key:7} {m["note"]}')


def cmd_configure(a):
    """Set a podcast's text-to-speech model and voices (podcast.json). Changing them means the
    affected lines are generated again (and paid again) at the next build."""
    p = Project(a.project)
    changed = apply_choice(p, a)
    if a.dry_run:
        out(price_of_choice(p, changed)) if JSON else print('\n'.join(changed) or 'nothing changed')
        return
    if changed:
        save_json(p.path('podcast.json'), p.cfg)
        emit('project', p, 'configured: ' + ', '.join(changed[:5]) + (' ...' if len(changed) > 5 else ''))
    say('\n'.join(changed) or 'nothing changed',
        {'project': p.slug, 'changed': changed, 'tts': p.tts, 'voices': p.cfg['voices']})


def apply_choice(p, a):
    """The model, voices and pronunciation given on the command line, applied to the project in memory."""
    try:
        table = json.loads(a.pronunciation) if a.pronunciation is not None else None
    except ValueError:
        raise PodcastzError('--pronunciation expects a JSON object {"written": "spoken"}') from None
    changed = voices.choose(p.cfg, p.lang, a.model, a.voice, a.episode_voice, table)
    p.use_config()
    return changed


def price_of_choice(p, changed):
    """What the podcast costs with the chosen model and voices, before anything is saved."""
    p.require_audio_config()
    model, lines, chars, new, new_lines, sample, without = p.tts['model'], 0, 0, 0, 0, 0, set()
    for md in p.episodes():
        texts = [p.spoken(t) for _, t in p.lines(md)]
        lines, chars = lines + len(texts), chars + sum(map(len, texts))
        try:
            todo = [len(t) for _, t, _, s in p.plan(md) if not done(s)]
        except PodcastzError:
            without |= {s for s in p.cfg['speakers'] if not (p.cfg.get('episodes', {}).get(md[:2], {}).get(s)
                                                             or p.cfg.get('voices', {}).get(s))}
            todo = [len(t) for t in texts]
        new, new_lines = new + sum(todo), new_lines + len(todo)
        sample = sample or min(SAMPLE_CHARS, sum(todo))
    return {'project': p.slug, 'changed': changed, 'model': model, 'lines': lines, 'chars': chars,
            'to_generate': new, 'lines_to_generate': new_lines, 'usd': round(cost(new, model, p.lang), 2),
            'usd_max': round(cost(complete_limit(new, 0, 0), model, p.lang), 2),
            'usd_sample': round(cost(sample, model, p.lang), 2), 'without_voice': sorted(without)}


def cmd_sample(a):
    p = Project(a.project)
    apply_choice(p, a)
    p.require_audio_config()
    eps = p.episodes(a.episode)
    if not eps:
        raise PodcastzError('No episode scripts in text/')
    md = eps[0]
    plan, total = [], 0
    for row in p.plan(md):
        if plan and total + len(row[1]) > a.chars:
            break
        plan.append(row)
        total += len(row[1])
    new = sum(len(t) for _, t, _, s in plan if not done(s))
    if new and not confirm(f'Sample {md[:-3]}: {len(plan)} lines, {new:,} new chars '
                           f'~ ${cost(new, p.tts["model"], p.lang):.2f}. Generate?', a.yes):
        return
    generate(p, plan)
    res = mix(p, [s for *_, s in plan], p.path('audio', 'samples', f'sample-{md[:2]}-{p.tts["model"]}.mp3'))
    d = duration(res)
    measured = round(total / (d / 3600)) if d else None
    emit('audio', p, f'sample {md[:2]} ready')
    say(f'OK   {res}: {d / 60:.1f} min; measured {measured:,} chars/hour '
        f'(languages.json {p.lang}: {chars_per_hour(p.lang, p.tts["model"]):,})',
        {'event': 'sample', 'file': res, 'seconds': round(d, 2), 'chars_per_hour': measured, 'episode': md[:-3],
         'model': p.tts['model'], 'voices': {who: v for who, _, v, _ in plan}})


def cmd_build(a):
    """Generate missing lines and assemble the episodes; with --complete everything the audio still needs.

    --complete also generates lines known to miss words again (once) and checks lines not checked yet. With --repair
    lines that still miss words, also those found on the way, are repaired (see repair); the end is certain: every
    line gets at most three recordings, and all together never cost more than complete_limit.
    """
    p = Project(a.project)
    p.require_audio_config()
    plans = {md: p.plan(md) for md in p.episodes(a.episode)}
    again, known = {}, verify.Results(p) if a.complete else None
    if a.complete:
        again = {md: [i for i, (*_, seg) in enumerate(pl) if (known.get(seg) or {}).get('missing')]
                 for md, pl in plans.items()}
        plans = {md: pl for md, pl in plans.items() if again[md]
                 or audio_status(p, md, sum(not done(s) for *_, s in pl)) != 'current'
                 or any(not known.get(s) for *_, s in pl)}
    new = sum(len(t) for pl in plans.values() for _, t, _, s in pl if not done(s))
    faulty = sum(len(plans[md][i][1]) for md in plans for i in again.get(md, []))
    unchecked = sum(len(t) for pl in plans.values() for _, t, _, s in pl if done(s) and a.complete and not known.get(s))
    limit = complete_limit(new, faulty, unchecked)
    new += faulty
    model = p.tts['model']
    usd = round(cost(new, model, p.lang), 2)
    say(f'{len(plans)} episodes; {new:,} chars to generate ~ ${usd:.2f} ({model})'
        + (f', at most ${cost(limit, model, p.lang):.2f} with repairs' if a.complete and a.repair else ''),
        {'event': 'plan', 'episodes': len(plans), 'to_generate': new, 'usd': usd, 'model': model})
    if a.dry_run or ((new or (a.complete and a.repair and limit)) and not confirm('Generate?', a.yes)):
        return
    if a.complete and plans:
        try:
            prepare_check(a.yes)
        except (PodcastzError, OSError) as e:  # the audio can be finished without the check
            say(f'Recordings are not checked: {e}', {'event': 'log', 'message': f'Recordings are not checked: {e}'})
    sent, failed, planned = 0, 0, new
    for md, plan in plans.items():
        ep = md[:-3]

        def progress(i, n, s, ep=ep):
            if JSON:
                out({'event': 'progress', 'episode': ep, 'line': i, 'lines': n, 'chars_sent': s})
            else:
                print(f'\r  {ep}: {i}/{n}', end='', flush=True)
        fresh = [(i, seg) for i, (*_, seg) in enumerate(plan) if not done(seg)]
        check = [i for i, _ in fresh]
        if a.complete:
            check = [i for i, (*_, seg) in enumerate(plan) if i in again[md] or not known.get(seg)]
        planned -= sum(len(plan[i][1]) for i in {*again.get(md, []), *(i for i, _ in fresh)})
        try:
            if again.get(md):
                sent += regenerate(p, plan, again[md], on_progress=progress)
            sent += generate(p, plan, on_progress=progress)
            if not JSON:
                print()
        except PodcastzError as e:
            failed += 1
            say(f'\nFAIL {ep}: {e}', {'event': 'error', 'episode': ep, 'message': str(e)})
            if isinstance(e, AccountError):
                break  # the other episodes would fail the same way
            continue
        if a.complete and a.repair:
            sent += repair(p, md, plan, check, limit - sent - planned)
        else:
            check_new(p, md, plan, check)
        if a.complete and audio_status(p, md, 0) == 'current':
            say(f'OK   {ep}: checked', {'event': 'episode', 'episode': ep, 'file': p.path('audio', ep + '.mp3'), 'seconds': 0})
            continue
        res = mix_episode(p, md)
        d = duration(res)
        say(f'OK   {ep}: {d / 60:.1f} min -> {res}',
            {'event': 'episode', 'episode': ep, 'file': res, 'seconds': round(d, 2)})
    spent = round(cost(sent, model, p.lang), 2)
    emit('audio', p, f'build finished: {len(plans) - failed} episodes, ~${spent:.2f}')
    say(f'Characters sent: {sent:,} (~ ${spent:.2f})',
        {'event': 'done', 'chars_sent': sent, 'usd': spent, 'failed': failed})
    copy_recordings(p)
    save_for_phone(p)
    return 1 if failed else 0


def check_new(p, md, plan, indexes):
    """Check lines generated just now, when the check is set up; a failure never spoils a paid build."""
    if indexes and verify.model_ready() and verify.supported():
        try:
            check_lines(p, md, plan, indexes)
        except PodcastzError as e:
            say(str(e), {'event': 'log', 'message': str(e)})


def complete_limit(new, faulty, unchecked):
    """The most characters build --complete --repair sends: a faulty line up to three times, and a reserve for
    faults found in new and unchecked lines (about one line in forty)."""
    return new + 3 * faulty + ((new + unchecked) // 10 + 1000 if new or unchecked else 0)


def repair(p, md, plan, indexes, budget):
    """Check lines and fix those with missing words: record the line once more, and when words are still missing,
    record just them and join them to the line. Sends at most `budget` characters; returns characters sent."""
    if not indexes or not (verify.model_ready() and verify.supported()):
        return 0
    known, sent, ep = verify.Results(p), 0, md[:-3]

    def missing(i):
        return (known.get(plan[i][3]) or {}).get('missing')
    try:
        check_lines(p, md, plan, indexes, known, report=False)
        for i in indexes:
            for again in (True, False):
                if not missing(i) or len(plan[i][1]) > budget - sent:
                    break
                note = (f'{ep} line {i + 1}: "{missing(i)}" is missing, '
                        + ('recording the line again' if again else 'recording the missing words separately'))
                say('  ' + note, {'event': 'log', 'message': note})
                sent += regenerate(p, plan, [i]) if again else add_missing(p, plan, i, missing(i))
                check_lines(p, md, plan, [i], known, report=False)
    except (PodcastzError, OSError, subprocess.CalledProcessError) as e:  # never spoils a paid build
        say(str(e), {'event': 'log', 'message': f'{ep}: {e}'})
    for i in indexes:
        if missing(i):
            say(f'  {ep} line {i + 1}: not spoken: "{missing(i)}"',
                {'event': 'faulty', 'episode': ep, 'line': i + 1, 'missing': missing(i)})
    return sent


def check_lines(p, md, plan, indexes, known=None, report=True):
    """Transcribe lines (0-based) and report those with missing words; returns their number."""
    known, faulty = known or verify.Results(p), 0
    try:
        for n, i in enumerate(indexes):
            _, text, _, seg = plan[i]
            missing = known.check(seg, text, p.lang)['missing']
            if missing:
                faulty += 1
            if missing and report:
                say(f'  {md[:-3]} line {i + 1}: not spoken: "{missing}"',
                    {'event': 'faulty', 'episode': md[:-3], 'line': i + 1, 'missing': missing})
            if JSON:
                out({'event': 'checking', 'episode': md[:-3], 'line': n + 1, 'lines': len(indexes)})
    finally:
        known.save()
    return faulty


def prepare_check(yes):
    """Make sure recordings can be transcribed, downloading the model when needed; False when the user declines."""
    if not verify.supported():
        raise PodcastzError('This ffmpeg cannot transcribe: install a full build of ffmpeg 8 or newer')
    if not verify.model_ready():
        if not confirm(f'Download the speech recognition model once ({verify.MODEL_BYTES / 1e6:.0f} MB)?', yes):
            return False
        last = [-1]

        def progress(got, total):
            if got * 100 // total != last[0]:
                last[0] = got * 100 // total
                if JSON:
                    out({'event': 'download', 'percent': last[0]})
                else:
                    print(f'\r  downloading: {last[0]} %', end='', flush=True)
        verify.download_model(progress)
        say('')
    return True


def cmd_verify(a):
    """Find generated lines in which the voice left out words (local transcription, free)."""
    p = Project(a.project)
    p.require_audio_config()
    if not prepare_check(a.yes):
        return
    known, lines, faulty = verify.Results(p), 0, 0
    for md in p.episodes(a.episode):
        plan = p.plan(md)
        todo = [i for i, (*_, seg) in enumerate(plan) if done(seg) and (a.all or not known.get(seg))]
        lines += len(todo)
        faulty += check_lines(p, md, plan, todo, known)
    say(f'{lines} lines checked, {faulty} with missing words', {'event': 'verified', 'lines': lines, 'faulty': faulty})


def cmd_redo(a):
    """Generate single lines again (paid) and assemble their episodes."""
    p = Project(a.project)
    p.require_audio_config()
    if a.line and len(a.episode or []) != 1:
        raise PodcastzError('--line needs exactly one episode (-e NN)')
    if not a.line and not a.faulty:
        raise PodcastzError('Say which lines: -e NN --line N [N ...], or --faulty')
    known, work = verify.Results(p), []
    for md in p.episodes(a.episode):
        plan = p.plan(md)
        if a.line:
            if any(not 1 <= n <= len(plan) for n in a.line):
                raise PodcastzError(f'{md[:-3]} has lines 1-{len(plan)}')
            todo = sorted({n - 1 for n in a.line})
        else:
            todo = [i for i, (*_, seg) in enumerate(plan) if (known.get(seg) or {}).get('missing')]
        if todo:
            work.append((md, plan, todo))
    if not work:
        say('Nothing to generate again', {'event': 'done', 'chars_sent': 0, 'usd': 0, 'failed': 0})
        return
    model = p.tts['model']
    chars = sum(len(plan[i][1]) for _, plan, todo in work for i in todo)
    lines = sum(len(todo) for *_, todo in work)
    if not confirm(f'Generate {lines} lines again: {chars:,} chars ~ ${cost(chars, model, p.lang):.3f} ({model})?', a.yes):
        return
    sent, failed = 0, 0
    for md, plan, todo in work:
        ep = md[:-3]
        try:
            sent += regenerate(p, plan, todo, on_progress=lambda i, n, s: say(
                f'  {ep}: {i}/{n}', {'event': 'progress', 'episode': ep, 'line': i, 'lines': n, 'chars_sent': s}))
        except PodcastzError as e:
            failed += 1
            say(f'FAIL {ep}: {e}', {'event': 'error', 'episode': ep, 'message': str(e)})
            if isinstance(e, AccountError):
                break
            continue
        check_new(p, md, plan, todo)
        res = mix_episode(p, md)
        if res:
            d = duration(res)
            say(f'OK   {ep}: {d / 60:.1f} min -> {res}',
                {'event': 'episode', 'episode': ep, 'file': res, 'seconds': round(d, 2)})
        else:
            say(f'{ep}: other lines are not generated yet', {'event': 'episode', 'episode': ep, 'file': None})
    spent = cost(sent, model, p.lang)
    emit('audio', p, f'{lines} lines generated again, ~${spent:.2f}')
    say(f'Characters sent: {sent:,} (~ ${spent:.3f})',
        {'event': 'done', 'chars_sent': sent, 'usd': round(spent, 3), 'failed': failed})
    copy_recordings(p)
    save_for_phone(p)
    return 1 if failed else 0


def cmd_mix(a):
    p = Project(a.project)
    for md in p.episodes(a.episode):
        res = mix_episode(p, md, a.out)
        say(f'OK   {md[:-3]} -> {res}' if res else f'SKIP {md[:-3]}: segments missing (run build)',
            {'event': 'episode', 'episode': md[:-3], 'file': res})
    if not a.out:
        copy_recordings(p)
        save_for_phone(p)


# ---------- second copy of the recordings ----------

def _copy_progress(what):
    def progress(n, total):
        if JSON:
            out({'event': 'copying', 'what': what, 'file': n, 'files': total})
        else:
            print(f'\r  {what} {n}/{total}', end='' if n < total else '\n', flush=True)
    return progress


def _say_copied(r, event, text):
    say(text + (f'; {len(r["conflicts"])} files are different there and were left alone' if r['conflicts'] else ''), {'event': event, **r})


def copy_recordings(p):
    """After generating: the copy of the user's own podcasts is updated by itself. Never spoils the finished work."""
    try:
        if recordings.own(p) and recordings.config()['kind'] in ('folder', 's3'):
            r = recordings.backup(p, on_progress=_copy_progress('copying'))
            if r['copied'] or r['conflicts']:
                _say_copied(r, 'backup', f'{r["copied"]} recordings copied to {r["place"]}')
    except (PodcastzError, OSError, ValueError) as e:
        text = f'The recordings are finished, but not copied: {e}'
        say(text, {'event': 'log', 'message': text})


def _save_for_phone(p):
    r = phone.save(p)
    text = f'{p.slug}: {"saved for the phone" if r["changed"] else "the phone folder has it already"}'
    say(text, {'event': 'phone', 'slug': p.slug, **r})


def save_for_phone(p, done_='The recordings are finished'):
    """After generating: the package in the folder for the phone is replaced. Never spoils the finished work."""
    try:
        if phone.config()['path'] and phone.is_on(p) and phone.status(p)['episodes']:
            _save_for_phone(p)
    except (PodcastzError, OSError, ValueError) as e:
        text = f'{done_}, but not saved for the phone: {e}'
        say(text, {'event': 'log', 'message': text})


def cmd_look(a):
    """The description, icon and picture of a podcast in lists; changed ones also go to the phone folder."""
    if a.themes:
        found = [{'id': t['id'], 'name': t['name'], 'icon': t['icon'],
                  **({'image': look.data_uri('cover.png', look.builtin(t['id']))} if a.image else {})} for t in look.themes().values()]
        return say('\n'.join(f'{t["id"]}: {t["icon"]} {t["name"]}' for t in found), {'themes': found})
    if not a.project:
        raise PodcastzError('look needs a project')
    p = Project(a.project)
    cover, image = a.cover, None
    if cover == '-':
        cover, image = None, sys.stdin.read()  # base64, from the app
    elif cover and cover not in look.themes() and os.path.isfile(cover):
        with open(cover, 'rb') as f:
            cover, image = None, f.read(look.MAX_COVER + 1)
    if any(x is not None for x in (a.description, a.icon, cover, image)):
        look.change(p, a.description, a.icon, cover, image)
        save_for_phone(p, 'The look is saved')
    seen = look.of(p)
    if a.image:
        seen['image'] = look.data_uri(*look.picture(p, seen))
    say(f'{seen["icon"]} {p.cfg.get("title") or p.slug} (picture: {seen["cover"]})' + (f'\n{seen["description"]}' if seen['description'] else ''), seen)


def cmd_phone(a):
    if a.action == 'config':
        if a.folder is not None and a.none:
            raise PodcastzError('Choose one of --folder, --none')
        if a.folder is not None or a.none:
            phone.set_folder(a.folder)
        d = phone.described()
        return say(d['path'] or 'No folder for the phone', d)
    if not a.project:
        raise PodcastzError(f'phone {a.action} needs a project')
    projects = [Project(x) for x in a.project]
    if a.action == 'status':
        st = [phone.status(p) for p in projects]
        return say('\n'.join(f'{x["slug"]}: {"on" if x["on"] else "off"}, {x["saved"] or "not saved"}' for x in st), {'podcasts': st})
    for p in projects:
        if a.action == 'off':
            removed = phone.switch(p, False)
            say(f'{p.slug}: off' + (', taken out of the folder' if removed else ''), {'event': 'phone_off', 'slug': p.slug, 'removed': removed})
            continue
        if a.action == 'on':
            phone.switch(p, True)
        if phone.config()['path'] and phone.is_on(p) and phone.status(p)['episodes']:
            _save_for_phone(p)
    if JSON:
        out({'event': 'done_phone'})


def cmd_recordings(a):
    if a.action == 'config':
        kinds = [k for k, on in (('folder', a.folder is not None), ('s3', a.s3), ('together', a.together), (None, a.none)) if on]
        if len(kinds) > 1:
            raise PodcastzError('Choose one of --folder, --s3, --together, --none')
        if kinds:
            recordings.set_config(kinds[0], a.folder, a.endpoint, a.region, a.bucket, a.prefix, a.link)
        d = recordings.described()
        return say({'folder': f'Copied to {d.get("path")}', 's3': f'Copied to {d["label"]}, keys: {d["keys"] or "missing"}',
                    'together': 'Kept with the podcasts, in a backed-up folder'}.get(d['kind'], 'Not copied anywhere'), d)
    if a.action == 'set-keys':
        # like API keys: read from stdin (two lines), never from the command line
        if sys.stdin.isatty():
            pair = input('Access key ID: '), getpass.getpass('Secret key: ')
        else:
            pair = sys.stdin.readline(), sys.stdin.readline()
        secrets_store.set_s3_keys(*pair)
        return say('Stored in the OS credential store', {'keys': 'store'})
    if a.action == 'delete-keys':
        return say('Deleted' if secrets_store.delete_s3_keys() else 'Nothing stored', {'keys': secrets_store.s3_source()})
    if a.action == 'test':
        recordings.test()
        return say('The place works: a file was written and read back', {'ok': True})
    if not a.project:
        raise PodcastzError(f'recordings {a.action} needs a project')
    p = Project(a.project)
    if a.action == 'status':
        st = recordings.status(p)
        say(f'{st["files"]} recordings ({st["bytes"] / 1e6:.0f} MB), {st["pending"]} not copied, {len(st["missing"])} episodes not on this computer', st)
    elif a.action == 'backup':
        r = recordings.backup(p, prefer_local=a.prefer == 'local', on_progress=_copy_progress('copying'))
        _say_copied(r, 'backup', f'{r["copied"]} recordings copied to {r["place"]}')
    else:
        r = recordings.restore(p, prefer_backup=a.prefer == 'copy', on_progress=_copy_progress('getting'))
        _say_copied(r, 'restored', f'{r["copied"]} recordings brought from {r["place"]}')


def cmd_publish(a):
    p = Project(a.project)
    target = p.cfg.get('publish_dir')
    if not target:
        raise PodcastzError('Set "publish_dir" in podcast.json')
    os.makedirs(target, exist_ok=True)
    copied = []
    for f in sorted(os.listdir(p.path('audio'))):
        src, dst = p.path('audio', f), os.path.join(target, f)
        if not f.endswith('.mp3'):
            continue
        if os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(src) \
                and os.path.getmtime(dst) >= os.path.getmtime(src):
            continue
        shutil.copy2(src, dst)
        copied.append(f)
    readme = p.path('text', 'README.md')
    if os.path.exists(readme):
        shutil.copy2(readme, os.path.join(target, 'README.md'))
    emit('audio', p, f'published {len(copied)} files')
    say('\n'.join([f'copied {f}' for f in copied] + [f'Published to {target}']),
        {'event': 'published', 'target': target, 'copied': copied})


def cmd_pack(a):
    p = Project(a.project)
    r = package.pack(p, a.out, a.episode)
    text = [f'{r["file"]} ({r["bytes"] / 1e6:.1f} MB, {len(r["episodes"])} episodes)']
    if r['missing']:
        text.append(f'without audio, left out: {", ".join(r["missing"])}')
    if r['untimed']:
        text.append(f'without text and chapters (run podcastz mix): {", ".join(r["untimed"])}')
    say('\n'.join(text), {'event': 'packed', **r})


def cmd_prune(a):
    p = Project(a.project)
    used = {os.path.normcase(s) for md in p.episodes() for *_, s in p.plan(md)}
    stale = []
    for sub in ('tts', 'norm'):
        for dp, _, files in os.walk(p.path('cache', sub)):
            for f in files:
                if f == 'concat.txt':
                    continue
                key = f.rsplit('-', 1)[0] if sub == 'norm' else f[:-4]
                seg = os.path.join(p.path('cache', 'tts', os.path.basename(dp)), key + '.mp3')
                if os.path.normcase(seg) not in used:
                    stale.append(os.path.join(dp, f))
    say(f'{len(stale)} unused cache files', {'unused': len(stale)})
    if stale and confirm('Delete them? (TTS segments were paid for)', a.yes):
        for f in stale:
            os.remove(f)
        say('deleted', {'deleted': len(stale)})


# ---------- keys ----------

def cmd_key(a):
    if a.action == 'status':
        st = secrets_store.status()
        if JSON:
            out({'store': secrets_store.store_available(), 'keys': st})
            return
        print(f'OS credential store: {"available" if secrets_store.store_available() else "not available"}')
        for s in st:
            print(f'  {s["provider"]:12} {s["source"] or "missing":28} (env: {", ".join(s["env"])})')
        return
    if not a.provider:
        raise PodcastzError(f'key {a.action} needs a provider: {", ".join(secrets_store.providers())}')
    if a.action == 'set':
        # The value is read from stdin, never from the command line (it would show in process lists).
        value = getpass.getpass(f'{a.provider} API key: ') if sys.stdin.isatty() else sys.stdin.readline()
        secrets_store.set_key(a.provider, value)
        say(f'{a.provider}: stored in the OS credential store', {'provider': a.provider, 'source': 'store'})
    elif a.action == 'delete':
        ok = secrets_store.delete_key(a.provider)
        say(f'{a.provider}: {"deleted" if ok else "nothing stored"}', {'provider': a.provider, 'deleted': ok})
    elif a.action == 'test':
        ok, msg = secrets_store.verify(a.provider)
        say(f'{a.provider}: {msg}', {'provider': a.provider, 'ok': ok, 'message': msg})
        return 0 if ok else 1


# ---------- workspace, requests, app, hooks ----------

def need_ws():
    ws = wsmod.find()
    if not ws:
        raise PodcastzError(f'Not inside a podcastz workspace (no {wsmod.MARKER} here or above); '
                            f'create one with `podcastz workspace init <dir>`')
    return ws


def repo_of(path):
    """The repository a folder belongs to (nearest folder with .git): name, root and a one-line
    description from its README, so the app can say which project a podcast belongs to."""
    import re
    d = os.path.abspath(path)
    while True:
        if os.path.exists(os.path.join(d, '.git')):
            break
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent
    about = ''
    for name in ('README.md', 'readme.md', 'README'):
        f = os.path.join(d, name)
        if os.path.isfile(f):
            with open(f, encoding='utf-8', errors='replace') as fh:
                para = []
                for line in fh:
                    s = line.strip()
                    if not s:
                        if para:
                            break
                        continue
                    if s.startswith(('#', '[![', '![', '<', '>', '|', '```')) or set(s) <= set('=-'):
                        if para:
                            break
                        continue
                    para.append(s)
            text = ' '.join(para)
            text = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', text)  # links → their text
            text = re.sub(r'[*_`]', '', text)
            about = text if len(text) <= 240 else text[:237].rsplit(' ', 1)[0] + '…'
            break
    return {'name': os.path.basename(d), 'root': d, 'about': about}


def project_summary(p):
    """What the app lists for a project: title, language, stage, episodes, sources, folder, its repository."""
    return {'slug': p.slug, 'dir': p.dir, 'title': p.cfg.get('title'), 'language': p.lang, 'state': p.state(),
            'episodes': len(p.episodes()), 'look': look.of(p), 'owner': p.cfg.get('owner', {}).get('kind', 'own'),
            'sources': {st: len(sources.items(p, st)) for st in sources.STATUSES}, 'repo': repo_of(p.dir),
            'speakers': p.cfg.get('speakers', []), 'voices': p.cfg.get('voices', {}),
            'tts': {'provider': p.cfg.get('tts', {}).get('provider'), 'model': p.cfg.get('tts', {}).get('model')}}


def cmd_info(a):
    """Summary of one project by path or slug (also for project folders outside any workspace)."""
    p = Project(a.project)
    s = project_summary(p)
    own, usual = p.cfg.get('episodes') or {}, p.cfg.get('voices') or {}
    s['episode_voices'] = {md[:-3]: {w: own.get(md[:2], {}).get(w) or usual.get(w) for w in s['speakers']} for md in p.episodes()}
    s['voice_sets'] = {prov: {'voices': v.get('voices') or {}, 'episodes': v.get('episodes') or {}}
                       for prov, v in (p.cfg.get('voice_sets') or {}).items()}
    s['pronunciation'] = p.cfg.get('pronunciation') or {}
    s['instructions'] = bool(p.tts.get('instructions') or any((v.get('tts') or {}).get('instructions')
                                                              for v in (p.cfg.get('voice_sets') or {}).values()))
    say(f'{s["slug"]}: {s["title"]} ({s["language"] or "language not set"}), stage {s["state"].get("stage")}, '
        f'{s["episodes"]} episodes - {s["dir"]}', s)


def handoff_text():
    from importlib import resources
    return resources.files('podcastz.templates').joinpath('handoff.md').read_text(encoding='utf-8')


def order_prompt(title=None):
    from importlib import resources
    text = resources.files('podcastz.templates').joinpath('order.md').read_text(encoding='utf-8')
    title = ' '.join((title or '').split())
    return text.replace('{what}', f'a podcast "{title}"' if title else 'a podcast').strip() + '\n'


def cmd_storage(a):
    p = Project(a.project)
    if a.action == 'status':
        st = storage.status(p)
        if st['kind'] == 'git':
            text = (f'Git repository {st["root"]}, branch {st["branch"]}, remote {st["remote_url"] or "none"}\n'
                    f'{len(st["files"])} changed files, versions: {", ".join(v["name"] for v in st["versions"]) or "none"}')
        else:
            text = f'Synchronised by {st["service"]}' if st['service'] else 'On this computer only: keep it in a git repository or a synchronised folder'
        return say(text, st)
    r = storage.push(p, a.message) if a.action == 'push' else storage.version(p, a.name, a.message)
    say(f'{"Version " + r["version"] + ": " if "version" in r else ""}{r["files"]} files saved'
        f'{", sent to " + r["remote"] if r["pushed"] else "" if r["remote"] else " on this computer (the repository has no remote)"}', r)


def cmd_handoff(a):
    """Instructions for another AI session that wants podcasts made in its own repository; with --prompt
    the text the user gives that session (or its user) to start."""
    text = order_prompt(a.title) if a.prompt else handoff_text()
    if JSON:
        out({'text': text})
    else:
        print(text)


def find_app():
    """The installed desktop app, or None."""
    if os.environ.get('PODCASTZ_APP'):
        return os.environ['PODCASTZ_APP']
    if sys.platform == 'win32':
        for base in (os.environ.get('ProgramFiles'), os.environ.get('LOCALAPPDATA') and
                     os.path.join(os.environ['LOCALAPPDATA'], 'Programs')):
            if base:
                exe = os.path.join(base, 'podcastz', 'podcastz-app.exe')
                if os.path.isfile(exe):
                    return exe
        return None
    if sys.platform == 'darwin':
        return '/Applications/podcastz.app' if os.path.isdir('/Applications/podcastz.app') else None
    return shutil.which('podcastz-app')


def cmd_open(a):
    """Open a podcast folder in the desktop app (starts it, or brings the running app to that podcast)."""
    import subprocess
    p = Project(a.project or os.getcwd())
    app = find_app()
    if not app:
        raise PodcastzError('The podcastz app is not installed (https://github.com/drzdez/podcastz/releases); '
                            'set PODCASTZ_APP to its executable if it lives elsewhere')
    env = {k: v for k, v in os.environ.items() if k != 'PODCASTZ_SPAWNED_BY_APP'}  # the app refuses that marker
    if sys.platform == 'darwin':
        cmd = ['open', '-a', app, '--args', p.dir]
    else:
        cmd = [app, p.dir]
    kwargs = {'creationflags': 0x00000008 | 0x00000200} if sys.platform == 'win32' else {'start_new_session': True}
    subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     **kwargs)
    say(f'Opened {p.dir} in the podcastz app', {'opened': p.dir, 'app': app})


def cmd_workspace(a):
    if a.action == 'init':
        ws = wsmod.init(a.dir or os.getcwd(), a.marketplace)
        say(f'Workspace ready: {ws.dir}\n'
            f'- {wsmod.MARKER}, .podcastz/ (gitignored runtime files), .claude/settings.json enables the podcastz plugin\n'
            f'- create a podcast with `podcastz new <name>`, start your AI session in its folder (e.g. `claude`), '
            f'trust the folder and accept the plugin, then /podcastz:prepare',
            {'workspace': ws.dir})
        return
    if a.action in ('git', 'place'):
        st = storage.connect(a.dir or os.getcwd(), a.remote) if a.action == 'git' else storage.place_status(a.dir or os.getcwd())
        return say({'git': f'Git repository {st.get("root")}, remote {st.get("remote_url") or "none"}', 'synced': f'Synchronised by {st["service"]}',
                    'local': 'On this computer only'}[st['kind']], st)
    ws = need_ws()
    if a.action == 'session':
        slug = ws.project_of(os.path.abspath(a.dir or os.getcwd()))
        if not slug:
            raise PodcastzError(f'Not a podcast of the workspace {ws.dir}: {a.dir or os.getcwd()}')
        changed = ws.enable_plugin(slug)
        return say(f'{slug}: the podcastz plugin is enabled for AI sessions started in its folder',
                   {'project': slug, 'changed': changed, 'session': ws.session(slug)})
    projects = [{**project_summary(Project(os.path.join(ws.projects_dir, slug))), 'session': ws.session(slug)}
                for slug in ws.projects()]
    st = {'workspace': ws.dir, 'projects_dir': ws.projects_dir, 'repo': repo_of(ws.dir), 'projects': projects,
          'session': ws.session(), 'app': ws.app(),
          'requests': ws.requests()}
    if JSON:
        out(st)
        return
    print(f'Workspace {ws.dir}')
    s = st['session']
    if s:
        print(f'AI session in this folder: {s["state"]} ({s.get("updated", "")})')
    for pr in projects:
        print(f'  {pr["slug"]:30} {pr["state"].get("stage", "-"):10} {pr["episodes"]} ep, '
              f'sources {pr["sources"]["approved"]} approved / {pr["sources"]["proposed"]} proposed, '
              f'AI session {pr["session"]["state"] if pr["session"] else "not started"}')
    if st['requests']:
        print(f'{len(st["requests"])} pending requests for the AI sessions')


def cmd_request(a):
    ws = need_ws()
    if a.action == 'list':
        items = ws.requests(include_done=a.all)
        if JSON:
            out({'requests': items})
            return
        for r in items:
            print(f'{r["id"]}  {r["status"]:8} {r.get("project") or "-":20} {r["text"]}')
        return
    if a.action == 'add':
        if not a.text:
            raise PodcastzError('request add needs --text')
        r = ws.add_request(a.text, project=a.project, kind=a.kind)
        ws.emit('request', r['text'], r.get('project'), id=r['id'])
        say(f'{r["id"]} pending', r)
    else:
        if not a.id:
            raise PodcastzError('request done needs the request id')
        r = ws.finish_request(a.id, a.message)
        ws.emit('request', a.message, r.get('project'), id=r['id'], status='done')
        say(f'{r["id"]} done', r)


def cmd_app(a):
    ws = need_ws()
    if a.action == 'status':
        app = ws.app()
        say(f'app: {"running (pid " + str(app.get("pid")) + ")" if app else "not running"}', {'app': app})
    else:
        ws.emit('notify', a.message, a.project)
        say('sent', {'sent': True})


def cmd_hook(a):
    """Plugin hooks: report the session to the workspace; give it pending requests. Never fails."""
    try:
        raw = sys.stdin.read() if not sys.stdin.isatty() else ''
        data = json.loads(raw) if raw.strip() else {}
        ws = wsmod.find(data.get('cwd'))
        if not ws:
            return 0
        state = {'session-start': 'idle', 'prompt': 'busy', 'stop': 'idle', 'session-end': 'ended'}[a.event]
        slug = ws.session_home(data.get('session_id'), data.get('cwd'))
        ws.set_session(slug, session_id=data.get('session_id'), client='claude-code', state=state,
                       cwd=data.get('cwd'), transcript=data.get('transcript_path'), project=slug)
        ws.emit('session', state, slug)
        if a.event == 'session-start' and slug and data.get('source') != 'resume':  # a resumed one has it already
            text = notes.session_context(Project(os.path.join(ws.projects_dir, slug)))
            if text:
                print(text + '\n')
        if a.event in ('session-start', 'prompt'):
            text = wsmod.pending_requests_text(ws, slug)
            if text:
                print(text)
    except Exception as e:  # a hook must never break the user's session
        print(f'podcastz hook: {e}', file=sys.stderr)
    return 0


# ---------- main ----------

def main(argv=None):
    global JSON
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(prog='podcastz', description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--version', action='version', version=__version__)
    ap.add_argument('--json', action='store_true', help='machine-readable output (JSON lines)')
    sub = ap.add_subparsers(dest='cmd', required=True)

    def cmd(name, fn, project=True, episodes=False):
        s = sub.add_parser(name)
        s.set_defaults(fn=fn)
        if project:
            s.add_argument('project', help='project folder or slug')
        if episodes:
            s.add_argument('-e', '--episode', nargs='+', metavar='NN', help='only these episodes (01 02 ...)')
        return s

    cmd('languages', cmd_languages, project=False)
    s = cmd('quote', cmd_quote, project=False)
    s.add_argument('--language', required=True)
    s.add_argument('--hours', type=float, required=True)
    s.add_argument('--model')
    s = cmd('new', cmd_new, project=False)
    s.add_argument('folder', help='new project folder, or a slug in the workspace / $PODCASTZ_HOME')
    s.add_argument('--title')
    s.add_argument('--language', help='audio language (may be left for the AI interview)')
    s.add_argument('--model', help=f'TTS model (default {PRICING["default_model"]})')
    s.add_argument('--speakers', help='comma-separated speaker names (default MODERATOR,GUEST)')
    cmd('info', cmd_info)
    s = cmd('handoff', cmd_handoff, project=False)
    s.add_argument('--prompt', action='store_true', help='the prompt that starts a podcast in another project')
    s.add_argument('--title', help='name or topic for the prompt')
    s = cmd('open', cmd_open, project=False)
    s.add_argument('project', nargs='?', help='podcast folder (default: the current folder)')
    s = cmd('state', cmd_state)
    s.add_argument('stage', nargs='?', choices=STAGES)
    s.add_argument('-m', '--message')
    cmd('check', cmd_check)
    cmd('episodes', cmd_episodes, episodes=True)
    s = cmd('source', cmd_source, project=False)
    s.add_argument('action', choices=['list', 'add', 'set', 'read', 'index'])
    s.add_argument('project')
    s.add_argument('id', nargs='?', help='source id (set, read) or a file name in sources/ (read)')
    s.add_argument('--title')
    s.add_argument('--origin', help='URL, document reference or path of the original')
    s.add_argument('--file', help='file in sources/ holding the extracted text')
    s.add_argument('--original', help='file in sources/ holding the downloaded original (PDF, Word, ...)')
    s.add_argument('--kind', help='e.g. web, standard, paper, book, user-file')
    s.add_argument('--status', choices=sources.STATUSES)
    s.add_argument('--by', default='session', choices=['session', 'user'])
    s.add_argument('--note')
    s.add_argument('--summary', help='what the source says, in a few sentences (for sources/index.md)')
    s.add_argument('--topics', help='comma-separated topics of the source')
    s = cmd('note', cmd_note, project=False)
    s.add_argument('action', choices=['list', 'add', 'index'])
    s.add_argument('project')
    s.add_argument('--kind', default='decision', choices=list(notes.KINDS))
    s.add_argument('--title')
    s.add_argument('--text')
    cmd('estimate', cmd_estimate, episodes=True)
    s = cmd('models', cmd_models, project=False)
    s.add_argument('project', nargs='?', help='podcast folder (prices in its language)')
    s.add_argument('--language')
    def choice(s):
        s.add_argument('--model', help='text-to-speech model id (podcastz models)')
        s.add_argument('--voice', action='append', metavar='SPEAKER=VOICE', help='voice of a speaker (repeatable)')
        s.add_argument('--episode-voice', action='append', metavar='NN:SPEAKER=VOICE',
                       help='voice in one episode (repeatable); an empty voice means the usual one')
        s.add_argument('--pronunciation', metavar='JSON',
                       help='{"written": "spoken"}: how models without instructions read abbreviations')
    s = cmd('configure', cmd_configure)
    choice(s)
    s.add_argument('--dry-run', action='store_true', help='only say what would change and what it would cost')
    s = cmd('voices', cmd_voices, project=False)
    s.add_argument('--provider', default='openai', choices=list(PRICING['providers']))
    s.add_argument('--language')
    s.add_argument('--prefer', metavar='LANGUAGE', help='language of the previews')
    s = cmd('voice-example', cmd_voice_example)
    s.add_argument('voice', help='voice ID')
    s.add_argument('--model')
    s.add_argument('--record', action='store_true', help='record it when there is none (paid)')
    s.add_argument('--yes', action='store_true', help='do not ask')
    s = cmd('rate-voice', cmd_rate_voice, project=False)
    s.add_argument('provider', choices=list(PRICING['providers']))
    s.add_argument('voice', help='voice ID')
    s.add_argument('--stars', type=int, help='1 to 3, 0 removes the rating')
    s.add_argument('--note', help='an empty text removes it')
    s.add_argument('--gender', help='how it sounds to you: female, male or neutral')
    s = cmd('sample', cmd_sample, episodes=True)
    s.add_argument('--chars', type=int, default=SAMPLE_CHARS)
    choice(s)  # tried without saving it
    s.add_argument('--yes', action='store_true')
    s = cmd('build', cmd_build, episodes=True)
    s.add_argument('--dry-run', action='store_true')
    s.add_argument('--complete', action='store_true',
                   help='also generate lines with missing words again and check lines not checked yet')
    s.add_argument('--repair', action='store_true',
                   help='with --complete: repair lines that still miss words (at most three recordings of a line)')
    s.add_argument('--yes', action='store_true', help='do not ask before spending credits')
    s = cmd('verify', cmd_verify, episodes=True)
    s.add_argument('--all', action='store_true', help='also lines checked before')
    s.add_argument('--yes', action='store_true', help='download the speech recognition model without asking')
    s = cmd('redo', cmd_redo, episodes=True)
    s.add_argument('--line', type=int, nargs='+', metavar='N', help='line numbers in the episode (1 = first)')
    s.add_argument('--faulty', action='store_true', help='all lines in which verify found missing words')
    s.add_argument('--yes', action='store_true', help='do not ask before spending credits')
    s = cmd('mix', cmd_mix, episodes=True)
    s.add_argument('--out', help='output directory instead of audio/')
    cmd('publish', cmd_publish)
    s = cmd('pack', cmd_pack, episodes=True)
    s.add_argument('--out', metavar='FILE', help='the ZIP to write (default <project>/delivery/<slug>.podcast.zip)')
    s = cmd('prune', cmd_prune)
    s.add_argument('--yes', action='store_true')
    s = cmd('key', cmd_key, project=False)
    s.add_argument('action', choices=['status', 'set', 'delete', 'test'])
    s.add_argument('provider', nargs='?')
    s = cmd('workspace', cmd_workspace, project=False)
    s.add_argument('action', choices=['init', 'status', 'session', 'git', 'place'])
    s.add_argument('dir', nargs='?')
    s.add_argument('--remote', metavar='URL', help='git: address of the remote repository')
    s.add_argument('--marketplace', default=wsmod.DEFAULT_MARKETPLACE,
                   help='plugin marketplace: GitHub owner/repo or a local path')
    s = cmd('recordings', cmd_recordings, project=False)
    s.add_argument('action', choices=['status', 'backup', 'restore', 'config', 'set-keys', 'delete-keys', 'test'])
    s.add_argument('project', nargs='?', help='project folder or slug (status, backup, restore)')
    s.add_argument('--prefer', choices=['local', 'copy'], help='which side wins when a recording differs on both')
    s.add_argument('--folder', metavar='DIR', help='config: a backed-up folder')
    s.add_argument('--s3', action='store_true', help='config: S3-compatible storage')
    s.add_argument('--endpoint', metavar='URL', help='address of the storage (default: Amazon S3 in the region)')
    s.add_argument('--region')
    s.add_argument('--bucket')
    s.add_argument('--prefix', metavar='FOLDER', help='folder in the bucket')
    s.add_argument('--link', metavar='URL', help='web address of the place, saved with the podcasts')
    s.add_argument('--together', action='store_true', help='config: the podcasts folder itself is backed up')
    s.add_argument('--none', action='store_true', help='config: no copy')
    s = cmd('look', cmd_look, project=False)
    s.add_argument('project', nargs='?', help='project folder or slug')
    s.add_argument('--description', metavar='TEXT', help='one or two sentences; empty removes it')
    s.add_argument('--icon', metavar='EMOJI', help='empty returns to the suggested one')
    s.add_argument('--cover', metavar='THEME|FILE', help='a built-in picture or an own one (PNG, JPEG, WebP), - reads base64 from stdin, empty returns to the suggested one')
    s.add_argument('--themes', action='store_true', help='list the built-in pictures')
    s.add_argument('--image', action='store_true', help='add the picture as a data URI')
    s = cmd('phone', cmd_phone, project=False)
    s.add_argument('action', choices=['config', 'status', 'save', 'on', 'off'])
    s.add_argument('project', nargs='*', help='project folders or slugs')
    s.add_argument('--folder', metavar='DIR', help='config: the folder, for example one shared from OneDrive')
    s.add_argument('--none', action='store_true', help='config: do not save for the phone')
    s = cmd('storage', cmd_storage, project=False)
    s.add_argument('action', choices=['status', 'push', 'version'])
    s.add_argument('project', help='project folder or slug')
    s.add_argument('--name', help='version name (default: the next number, v1, v2, …)')
    s.add_argument('-m', '--message', help='what changed')
    s = cmd('request', cmd_request, project=False)
    s.add_argument('action', choices=['list', 'add', 'done'])
    s.add_argument('id', nargs='?')
    s.add_argument('--text')
    s.add_argument('--project')
    s.add_argument('--kind', default='task')
    s.add_argument('-m', '--message')
    s.add_argument('--all', action='store_true')
    s = cmd('app', cmd_app, project=False)
    s.add_argument('action', choices=['status', 'notify'])
    s.add_argument('message', nargs='?')
    s.add_argument('--project')
    s = cmd('hook', cmd_hook, project=False)
    s.add_argument('event', choices=['session-start', 'prompt', 'stop', 'session-end'])

    a = ap.parse_args(argv)
    JSON = a.json
    try:
        return a.fn(a) or 0
    except PodcastzError as e:
        if JSON:
            out({'event': 'error', 'message': str(e)})
        else:
            print(f'error: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
