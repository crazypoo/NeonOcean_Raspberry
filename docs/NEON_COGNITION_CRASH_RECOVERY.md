# COGNITION-066 crash recovery acceptance

## Isolated process interruption

Run from the Raspberry checkout:

```sh
python3 -m unittest discover -s tests -p 'test_cognition_crash_recovery.py' -v
```

The test creates fresh temporary databases. It never opens a running aquarium's
database and kills only its own dedicated Python writer subprocess. POSIX is
required. To measure the selected test filesystem rather than the default
temporary filesystem, create a **separate diagnostic directory** and set
`NEONOCEAN_COGNITION_CRASH_TEST_PARENT` to that directory. Fresh subdirectories
are used and deleted on completion.

Each scenario fills the retention ring with different exact V2 memory records,
including a learned orca role and durable population model. The writer uses the
actual WorldStore fenced save and SQLite WAL/FULL configuration.

| Boundary | Expected reader before termination | Expected after restart |
|---|---|---|
| All SQL issued, before SQLite COMMIT | Previous committed head | Previous exact head, no partial metadata or delta |
| WorldStore.save returned, before caller acknowledgement | New committed head | New exact head, no fallback |

The test requires SIGKILL of the child, exact snapshot IDs, complete decoded
payload equality, SHA-256 equality, SQLite integrity check, delta replay equality,
retention continuity, matching last_snapshot metadata, successful subsequent
fenced save and rejection of stale fenced save.

## Physical storage acceptance remains separate

SIGKILL leaves the operating system, storage controller and power supply running.
It does not test the loss of kernel write buffers, SD-card internal caches,
filesystem failure, or a physically interrupted SQLite COMMIT. Do not disconnect
power from the running aquarium or its only SD card as part of this test.

For independent physical acceptance, use a dedicated disposable Pi/SD image,
separate test world and an external observer recording confirmed commit receipts
off-device. Record exact checkout, OS, SQLite version, filesystem and storage
model, power interruption boundary, previous acknowledged head/hash and next
candidate hash. After reboot, verify integrity, snapshot/delta identity and
cognition bytes against the off-device record; any acknowledged commit lost,
mixed state, unexpected fallback, or unrecoverable database is a failure.
An unacknowledged transaction can be either fully absent or fully committed, never
partially visible. Retain evidence for each boundary and do not grant a release
capacity or durability claim from a process-only test.

No physical-power result or executed test result is asserted by this document.
