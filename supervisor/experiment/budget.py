"""Transactional budget reservations.

Every provider request reserves its input, maximum generation and estimated
cost *before* dispatch, and the reservation is settled exactly once with the
reported usage. In-flight reservations count against the caps.

The rules are the ones in ``competition/AUTOMATION.md`` section 8:

* a confirmed 429 releases the rejected attempt's reservation;
* transport loss or missing usage keeps the reservation and marks it
  uncertain until provider records reconcile it;
* a live envelope is refused outright while the manifest forbids live calls.

Simulation runs use the same ledger with separately supplied caps, so the
offline pilot exercises reservation and settlement without pretending to be a
live call.
"""
from __future__ import annotations

from dataclasses import dataclass

from .util import Clock, parse_utc


class BudgetError(RuntimeError):
    """Base class for budget refusals."""


class BudgetExhausted(BudgetError):
    """A cap or the UTC deadline would be exceeded."""


class LiveRefused(BudgetError):
    """A live request was attempted under an offline envelope."""


class SettlementError(BudgetError):
    """A reservation was settled twice with different values, or after release."""


@dataclass(frozen=True)
class BudgetCaps:
    max_calls: int | None = None
    max_input_tokens: int | None = None
    max_output_tokens: int | None = None
    max_usd: float | None = None
    max_concurrent: int | None = 1
    stop_at_utc: str | None = None

    @classmethod
    def from_provider(cls, provider):
        """The live envelope recorded in the manifest's provider block."""
        return cls(
            max_calls=provider.get("max_live_calls"),
            max_input_tokens=provider.get("max_live_input_tokens"),
            max_output_tokens=provider.get("max_live_output_tokens"),
            max_usd=provider.get("max_estimated_usd"),
            max_concurrent=provider.get("max_concurrent_live_requests", 1),
            stop_at_utc=provider.get("stop_at_utc"),
        )

    def to_json(self):
        return {
            "max_calls": self.max_calls,
            "max_input_tokens": self.max_input_tokens,
            "max_output_tokens": self.max_output_tokens,
            "max_usd": self.max_usd,
            "max_concurrent": self.max_concurrent,
            "stop_at_utc": self.stop_at_utc,
        }


class Budget:
    """One run's reservation ledger, backed by the durable store."""

    def __init__(self, store, run_id, caps=None, live=False, allow_live=False,
                 clock=None):
        self.store = store
        self.run_id = run_id
        self.caps = caps if caps is not None else BudgetCaps()
        self.live = live
        self.allow_live = allow_live
        self.clock = clock if clock is not None else Clock()

    # -- caps --------------------------------------------------------------
    def _totals(self, rows):
        reserved = [row for row in rows if row["status"] in ("reserved", "uncertain")]
        settled = [row for row in rows if row["status"] == "settled"]
        calls = len(reserved) + len(settled)
        input_tokens = sum(row["input_tokens"] for row in reserved)
        output_tokens = sum(row["max_output_tokens"] for row in reserved)
        usd = sum(row["estimated_usd"] for row in reserved)
        for row in settled:
            input_tokens += row["actual_input"] or 0
            output_tokens += row["actual_output"] or 0
            usd += row["actual_usd"] or 0.0
        return {
            "calls": calls,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "usd": usd,
            "in_flight": len(reserved),
        }

    def _check_deadline(self, now):
        deadline = parse_utc(self.caps.stop_at_utc)
        if deadline is not None and now >= deadline:
            raise BudgetExhausted(
                f"UTC deadline {self.caps.stop_at_utc} has passed")

    def _check_caps(self, totals, extra_input, extra_output, extra_usd):
        caps = self.caps
        checks = (
            ("max_calls", totals["calls"] + 1, caps.max_calls),
            ("max_input_tokens", totals["input_tokens"] + extra_input,
             caps.max_input_tokens),
            ("max_output_tokens", totals["output_tokens"] + extra_output,
             caps.max_output_tokens),
            ("max_usd", totals["usd"] + extra_usd, caps.max_usd),
        )
        for name, wanted, cap in checks:
            if cap is not None and wanted > cap:
                raise BudgetExhausted(f"{name} would be {wanted}, cap is {cap}")
        if caps.max_concurrent is not None and \
                totals["in_flight"] + 1 > caps.max_concurrent:
            raise BudgetExhausted(
                f"max_concurrent would be {totals['in_flight'] + 1}, "
                f"cap is {caps.max_concurrent}")

    # -- reservations ------------------------------------------------------
    def reserve(self, input_tokens, max_output_tokens, estimated_usd=0.0,
                job_key=None, request_id=None, live=None):
        live = self.live if live is None else live
        if live and not self.allow_live:
            raise LiveRefused("the manifest does not allow live requests")
        if input_tokens < 0 or max_output_tokens < 0 or estimated_usd < 0:
            raise BudgetError("reservation values must be nonnegative")
        now = self.clock.iso()
        self._check_deadline(self.clock.now())
        rows = self.store.list_reservations(self.run_id)
        totals = self._totals(rows)
        self._check_caps(totals, input_tokens, max_output_tokens, estimated_usd)
        reservation_id = f"res-{len(rows) + 1:06d}"
        self.store.insert_reservation({
            "reservation_id": reservation_id,
            "run_id": self.run_id,
            "request_id": request_id,
            "job_key": job_key,
            "input_tokens": input_tokens,
            "max_output_tokens": max_output_tokens,
            "estimated_usd": estimated_usd,
            "created_at": now,
        })
        return reservation_id

    def settle(self, reservation_id, input_tokens, output_tokens, usd=None,
               now=None):
        now = now or self.clock.iso()
        row = self.store.get_reservation(reservation_id)
        usd = (row["estimated_usd"] if usd is None else usd)
        if row["status"] == "settled":
            same = (row["actual_input"] == input_tokens
                    and row["actual_output"] == output_tokens
                    and row["actual_usd"] == usd)
            if same:
                return row
            raise SettlementError(
                f"reservation {reservation_id!r} was already settled differently")
        if row["status"] == "released":
            raise SettlementError(
                f"reservation {reservation_id!r} was released and cannot be settled")
        with self.store.transaction():
            self.store.update_reservation(
                reservation_id, now=now, status="settled",
                actual_input=input_tokens, actual_output=output_tokens,
                actual_usd=usd)
        return self.store.get_reservation(reservation_id)

    def release(self, reservation_id, reason="released"):
        row = self.store.get_reservation(reservation_id)
        if row["status"] == "settled":
            raise SettlementError(
                f"reservation {reservation_id!r} is settled and cannot be released")
        if row["status"] == "released":
            return row
        with self.store.transaction():
            self.store.update_reservation(
                reservation_id, status="released", reason=reason)
        return self.store.get_reservation(reservation_id)

    def mark_uncertain(self, reservation_id, reason="transport loss"):
        row = self.store.get_reservation(reservation_id)
        if row["status"] != "reserved":
            raise BudgetError(
                f"reservation {reservation_id!r} is {row['status']}, not reserved")
        with self.store.transaction():
            self.store.update_reservation(
                reservation_id, status="uncertain", reason=reason)
        return self.store.get_reservation(reservation_id)

    def reconcile(self, reservation_id, input_tokens, output_tokens, usd=None):
        row = self.store.get_reservation(reservation_id)
        if row["status"] != "uncertain":
            raise BudgetError(
                f"reservation {reservation_id!r} is {row['status']}, not uncertain")
        return self.settle(reservation_id, input_tokens, output_tokens, usd)

    # -- reporting ---------------------------------------------------------
    def snapshot(self):
        rows = self.store.list_reservations(self.run_id)
        totals = self._totals(rows)
        return {
            "caps": self.caps.to_json(),
            "live": self.live,
            "allow_live": self.allow_live,
            "used": totals,
            "reservations": len(rows),
            "remaining": {
                "calls": None if self.caps.max_calls is None
                else self.caps.max_calls - totals["calls"],
                "input_tokens": None if self.caps.max_input_tokens is None
                else self.caps.max_input_tokens - totals["input_tokens"],
                "output_tokens": None if self.caps.max_output_tokens is None
                else self.caps.max_output_tokens - totals["output_tokens"],
                "usd": None if self.caps.max_usd is None
                else self.caps.max_usd - totals["usd"],
            },
        }
