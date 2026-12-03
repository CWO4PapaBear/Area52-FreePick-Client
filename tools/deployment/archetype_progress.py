"""Display-only build progress; never changes engineering or tester records."""


def summarize(archetypes, builds, statuses, spell_entries):
    ids = set(archetypes)
    if len(ids) != len(archetypes) or not ids:
        raise ValueError('Invalid Character Creation catalog')
    seen, audit = set(), []
    for build in builds:
        identity = build['id']
        if identity in seen:
            raise ValueError('Duplicate Featured build')
        seen.add(identity)
        requirements, missing = set(), []
        for spell in build['spells']:
            entries = spell_entries.get(str(spell), [])
            if len(entries) != 1:
                missing.append('Unmapped or ambiguous spell ' + str(spell))
            else:
                requirements.add(('advancement', entries[0]))
        requirements.update(('mystic', enchant) for enchant in build['enchants'])
        if not requirements:
            missing.append('Empty build')
        for key in sorted(requirements):
            if statuses.get(key) not in ('VERIFIED', 'CERTIFIED'):
                missing.append('%s %s not engineering verified' % key)
        if not build.get('ground_mount'):
            missing.append('Ground mount not assigned')
        if not build.get('flying_mount'):
            missing.append('Flying mount not assigned')
        audit.append(dict(id=identity, name=build['name'], revision=build['revision'],
                          qualifies=not missing, blockers=missing))
    total, featured = len(ids), len(seen)
    qualified = sum(row['qualifies'] for row in audit)
    return dict(Total=total, VERIFIED=featured, CERTIFIED=qualified,
                verified_percent=round(100*featured/total, 1),
                certified_percent=round(100*qualified/total, 1)), audit
