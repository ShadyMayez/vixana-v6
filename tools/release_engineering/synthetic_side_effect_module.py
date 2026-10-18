"""Disposable fixture only: its import writes a sentinel for detection tests."""
with open('/out/package_init.sentinel', 'x', encoding='utf-8') as marker:
    marker.write('synthetic package initializer effect\n')
