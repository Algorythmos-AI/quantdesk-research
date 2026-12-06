"""P&L attribution: net P&L of a round trip split into entry, exit, slippage and fees.

For a trade with direction d (+1 long, -1 short), quantity q and multiplier m, scale = d * q * m, and a reference
price r (the caller's mark for the trade, such as the session's reference; the entry decision price when none):

  entry      (r - entry_decision) * scale            what choosing the entry level did against r
  exit       (exit_decision - r) * scale             what choosing the exit level did against r
  slippage   ((entry_decision - entry_fill) + (exit_fill - exit_decision)) * scale
  fees       -fees
  net        entry + exit + slippage + fees = (exit_fill - entry_fill) * scale - fees

The identity is exact in Decimal arithmetic, and a test holds it for any inputs.
"""

from quantdesk_research.attribution.pnl import Attribution, AttributionDay, RoundTrip, attribute, split

__all__ = ["Attribution", "AttributionDay", "RoundTrip", "attribute", "split"]
