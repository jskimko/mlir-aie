"""Process-level simulator, v2. One factor per process:
  CP      ccmd  per command (write, blockwrite, maskwrite)        cword  per blockwrite payload word
          cmw   extra per maskwrite (read-modify-write)           cpatch per BD host-address patch (one per BD write)
  shim    R     push -> completion visible (start + token return) invB   per streamed word
          invBm per word of a stream that multicasts across columns (replaces invB for those pushes)
  sync    s     a sync whose token is already there               wake   a sync that blocks, after the token
Each column's shim serves its pushes in order, in parallel with the others; the CP executes the stream in order.
Above-floor = sim(entry) - sim(the entry's data path alone)."""


def run(ev, k, data_only=False):
    g = lambda n, dflt=0.0: k.get(n, dflt)
    t, done, ctrl_col = 0.0, {}, {}
    nxt_is = (
        lambda i, ctrl: i + 1 < len(ev) and ev[i + 1][0] == "P" and ev[i + 1][2] == ctrl
    )
    for i, e in enumerate(ev):
        if e[0] == "H":
            words, cmds = e[1], e[2]
            if data_only and not nxt_is(i, 0):
                continue
            if (
                data_only
            ):  # the floor entry's own data-BD programming: one BD blockwrite, its patch, a maskwrite, the queue write
                words = {
                    "BW": min(words.get("BW", 0), 8),
                    "W": min(words.get("W", 0), 1),
                    "MW": min(words.get("MW", 0), 1),
                }
                cmds = {kk: min(v, 1) for kk, v in words.items()}
            ncmd = sum(cmds.values())
            t += (
                g("ccmd") * ncmd
                + g("cword") * words.get("BW", 0)
                + g("cmw") * cmds.get("MW", 0)
            )
            # a block whose blockwrites are all 8-word BD writes carries one host-address patch per BD
            if cmds.get("BW", 0) and words.get("BW", 0) == 8 * cmds.get("BW", 0):
                t += g("cpatch") * cmds["BW"]
        elif e[0] == "P":
            col, ctrl, nbd, words = e[1], e[2], e[3], e[4]
            ncols = e[6] if len(e) > 6 else 1
            if data_only and ctrl:
                ctrl_col[col] = True
                continue
            start = max(t, done.get(col, 0.0))
            rate = g("invBm", g("invB")) if ncols > 1 else g("invB")
            done[col] = start + g("R") + words * rate
            ctrl_col[col] = bool(ctrl)
        elif e[0] == "S":
            col = e[1]
            if data_only and ctrl_col.get(col, False):
                continue
            dc = done.get(col, 0.0)
            t = t + g("s") if dc <= t else dc + g("wake")
    return t


def above(ev, k):
    return run(ev, k) - run(ev, k, data_only=True)
