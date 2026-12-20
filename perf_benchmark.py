"""
AccessRoute Performance Benchmark (NFR)
Measures backend A* route & barrier-rerouting latency across the 5-building campus graph
and asserts all dynamic reroutes finish well under the 5.0 second NFR target.
"""

from __future__ import annotations

import os
import statistics
import sys
import tempfile
import time

os.environ.setdefault("ACCESSROUTE_JWT_SECRET", "benchmark-secret-key-at-least-32-chars")

import db  # noqa: E402


def main() -> int:
    with tempfile.TemporaryDirectory() as tmpdir:
        test_db = os.path.join(tmpdir, "bench.db")
        db.init_db(test_db)

        scenarios = [
            ("Block A -> Seminar Hall (lift OK)", "main-gate", "seminar-hall", [], 8.3, True),
            ("Block A -> Seminar Hall (lift blocked)", "main-gate", "seminar-hall", ["e12"], 8.3, True),
            ("Block A -> Lib Reading Hall (lift ref)", "main-gate", "lib-reading-hall", ["e26"], 10.0, False),
            ("Block A -> Hostel Study (multi-building)", "main-gate", "hostel-study", ["e12", "e34"], 8.5, True),
            ("Auditorium -> Seminar Hall (5-bldg reroute)", "auditorium-foyer", "seminar-hall", ["e12"], 8.5, True),
        ]

        iterations = 200
        print("=== AccessRoute Phase-2 A* Rerouting Performance Benchmark (200x per scenario) ===")
        all_samples_ms: list[float] = []

        for label, src, dst, blocked_edges, max_slope, expect_found in scenarios:
            samples = []
            last_res = None
            for _ in range(iterations):
                t0 = time.perf_counter()
                last_res = db.compute_accessible_route(
                    source=src,
                    destination=dst,
                    mode="wheelchair",
                    step_free=True,
                    max_slope=max_slope,
                    min_width=75,
                    avoid_segments=blocked_edges,
                    db_path=test_db,
                )
                samples.append((time.perf_counter() - t0) * 1000.0)
            all_samples_ms.extend(samples)
            avg_ms = statistics.mean(samples)
            p95_ms = sorted(samples)[int(0.95 * len(samples)) - 1]
            max_ms = max(samples)
            dist = last_res["totalDistance"] if last_res else None
            print(
                f"  - {label:48s} | dist={str(dist):>5s}m | avg={avg_ms:.3f}ms | p95={p95_ms:.3f}ms | max={max_ms:.3f}ms"
            )
            assert bool(last_res and last_res.get("found")) == expect_found, (
                f"Unexpected route outcome for {label}: found={last_res.get('found') if last_res else None}"
            )

        # End-to-end DB write + barrier report + immediate A* reroute timing (R2 < 5s)
        t_r2_start = time.perf_counter()
        db.add_barrier(
            edge_id="e12",
            reason="out-of-service",
            location_label="Main Passenger Lift",
            reported_by="bench_user",
            notes="Lift failure during NFR benchmark",
            image_reference="/uploads/bench.png",
            scope="wheelchair",
            verification_status="Pending Verification",
            notify_staff=True,
            db_path=test_db,
        )
        reroute = db.compute_accessible_route(
            source="main-gate",
            destination="seminar-hall",
            mode="wheelchair",
            step_free=True,
            max_slope=8.3,
            min_width=75,
            db_path=test_db,
        )
        r2_ms = (time.perf_counter() - t_r2_start) * 1000.0
        print(
            f"  - R2 DB Barrier Insert + Campus Reload + A* Reroute  | dist={reroute['totalDistance']}m | total={r2_ms:.2f}ms (target < 5000ms)"
        )

        overall_max = max(max(all_samples_ms), r2_ms)
        if overall_max >= 5000.0:
            print(f"FAIL: Max latency {overall_max:.2f}ms exceeded 5000ms NFR target")
            return 1
        print(f"PASS: All benchmarks well under 5.0s NFR target (worst={overall_max:.2f}ms).")
        return 0


if __name__ == "__main__":
    sys.exit(main())
