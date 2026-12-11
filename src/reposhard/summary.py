"""The index summary block (blueprint 14.4, findings-implementation-7 item 2).

Every skipped file with its reason, counts per reason, counts per extension,
the history depth read and the shallow flag. No skipped file is silent.
"""


def build_summary(skipped, shallow, depth):
    lines = []
    lines.append("index summary:")
    lines.append(f"  history depth: {depth}")
    lines.append(f"  shallow clone: {'yes' if shallow else 'no'}")
    per_reason = {}
    per_ext = {}
    for row in skipped:
        per_reason[row["reason"]] = per_reason.get(row["reason"], 0) + 1
        ext = row.get("extension", "")
        per_ext.setdefault(row["reason"], {})
        per_ext[row["reason"]][ext] = per_ext[row["reason"]].get(ext, 0) + 1
    if not skipped:
        lines.append("  skipped files: none")
    else:
        lines.append(f"  skipped files: {len(skipped)}")
        for reason in sorted(per_reason):
            exts = per_ext[reason]
            ext_text = ", ".join(f"{e or '(none)'}: {n}" for e, n in sorted(exts.items()))
            lines.append(f"    {reason}: {per_reason[reason]} ({ext_text})")
            for row in sorted((r for r in skipped if r["reason"] == reason), key=lambda r: r["path"]):
                lines.append(f"      {row['path']}")
    return "\n".join(lines)
