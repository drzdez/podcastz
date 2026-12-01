"""Python side of the key-store interop check run on the Windows CI runner (devstack ADR 0006).

The desktop app (Rust) and the CLI (Python keyring) must read each other's entries. CI runs:
  1. `cargo test -- --ignored interop_write_for_python`   Rust writes service podcastz-interop-py
  2. `python keyring_interop.py check-rust-wrote`          Python reads and deletes them, writes podcastz-interop-rs
  3. `cargo test -- --ignored interop_read_from_python`   Rust reads and deletes those
Only throwaway services and dummy values are used.
"""
import sys

import keyring


def main(step):
    if step == 'check-rust-wrote':
        got = {u: keyring.get_password('podcastz-interop-py', u) for u in ('openai', 'elevenlabs')}
        assert got == {'openai': 'dummy-a', 'elevenlabs': 'dummy-b'}, got
        for u in got:
            keyring.delete_password('podcastz-interop-py', u)
        keyring.set_password('podcastz-interop-rs', 'openai', 'dummy-c')
        keyring.set_password('podcastz-interop-rs', 'elevenlabs', 'dummy-d')
        print('python read the entries written by rust and wrote its own')
    else:
        raise SystemExit(f'unknown step {step}')


if __name__ == '__main__':
    main(sys.argv[1])
