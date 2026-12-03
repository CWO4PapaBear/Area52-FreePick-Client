"""Preserve the reviewed baseline while permitting explicitly qualified additions."""
import hashlib


def validate_certifications(raw, config):
    policy = config.get('certification_additions')
    if policy is None:
        if hashlib.sha256(raw).hexdigest() != config['certification_sha256']:
            raise RuntimeError('Tester records changed; reconcile before activation')
        return
    current = {}
    try:
        for line in raw.decode('utf-8').splitlines():
            key, value = line.split('\t')
            if key in current or not key.isdecimal() or not value.isdecimal():
                raise ValueError('Invalid certification row')
            current[key] = int(value)
    except (ValueError, UnicodeError) as error:
        raise RuntimeError('Invalid tester certification snapshot') from error
    baseline = policy['baseline']
    if any(current.get(key) != value for key, value in baseline.items()):
        raise RuntimeError('Existing tester record removed or changed; reconcile before activation')
    allowed = set(map(str, policy['allowed_entries']))
    if any(key not in allowed or current[key] != 7 for key in current.keys() - baseline.keys()):
        raise RuntimeError('New certification conflicts with package scope; reconcile before activation')
