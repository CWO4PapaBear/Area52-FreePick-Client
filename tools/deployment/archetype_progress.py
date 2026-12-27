def summarize(archetypes, builds, statuses=None, spell_entries=None):
    ids = set(archetypes)
    if len(ids) != len(archetypes) or not ids:
        raise ValueError('Invalid Character Creation catalog')
    seen, audit = set(), []
    for build in builds:
        identity = build['id']
        if identity in seen:
            raise ValueError('Duplicate current build')
        seen.add(identity)
        if type(build.get('ready')) is not bool or type(build.get('featured', True)) is not bool:
            raise ValueError('Explicit current READY and Featured state required')
        audit.append(dict(id=identity, name=build['name'], revision=build['revision'],
                          featured=build.get('featured', True), ready=build['ready']))
    total = len(ids)
    featured = sum(row['featured'] for row in audit)
    ready = sum(row['ready'] for row in audit)
    return dict(Total=total, VERIFIED=featured, CERTIFIED=ready,
                verified_percent=round(100*featured/total, 1),
                certified_percent=round(100*ready/total, 1)), audit
