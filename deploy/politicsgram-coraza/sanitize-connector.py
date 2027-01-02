"""Replace the pinned Coraza connector's raw match logger at build time."""

import hashlib
import re
import sys
from pathlib import Path


UPSTREAM_SHA256 = "658bb47a9cc412894f48e7a560d151aa3f087f23023865748fbe22db0e0b0b3b"

RULE_COUNTS = """func newErrorCb(logger *zap.Logger) func(types.MatchedRule) {
	logger = logger.Named("rule_ids")
	var mu sync.Mutex
	var counts map[int]uint64
	return func(mr types.MatchedRule) {
		id := mr.Rule().ID()
		if id <= 0 {
			return
		}
		mu.Lock()
		defer mu.Unlock()
		if counts == nil {
			counts = make(map[int]uint64)
			time.AfterFunc(15*time.Second, func() {
				mu.Lock()
				window := counts
				counts = nil
				mu.Unlock()
				logger.Info("coraza_rule_counts", zap.Any("counts", window))
			})
		}
		if _, seen := counts[id]; seen || len(counts) < 4096 {
			counts[id]++
		}
	}
}
"""


def main():
    original = Path(sys.argv[1]).resolve()
    raw = original.read_bytes()
    if hashlib.sha256(raw).hexdigest() != UPSTREAM_SHA256:
        raise SystemExit("Pinned Coraza connector source did not match the reviewed checksum")
    source = raw.decode("utf-8")
    source = source.replace('\t"strings"\n', '\t"strings"\n\t"sync"\n\t"time"\n', 1)
    source, replaced = re.subn(r"(?ms)^func newErrorCb\([^\n]+\{.*?^}\n", RULE_COUNTS, source)
    if replaced != 1 or "mr.ErrorLog()" in source:
        raise SystemExit("Could not replace exactly one raw match callback")
    source = source.replace(
        "WithErrorCallback(newErrorCb(m.logger)).\n\t\tWithDebugLogger(newLogger(m.logger))",
        "WithErrorCallback(newErrorCb(m.logger))",
        1,
    )
    if "WithDebugLogger(" in source:
        raise SystemExit("Could not remove the connector debug logger")
    original.write_bytes(source.encode("utf-8"))


if __name__ == "__main__":
    main()
