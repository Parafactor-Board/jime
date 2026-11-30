import sys
from collections import defaultdict

import dnfile

DLL = r"C:\Program Files (x86)\Steam\steamapps\common\Journeys in Middle-earth\JiME_Data\Managed\Assembly-CSharp.dll"

pe = dnfile.dnPE(DLL)
md = pe.net.mdtables

types = md.TypeDef.rows
methods = md.MethodDef.rows
fields = md.Field.rows


def type_ranges():
    """Yield (type_row, method_indices, field_indices) using list ownership."""
    for i, t in enumerate(types):
        yield i, t


def tname(t):
    ns = str(t.TypeNamespace) if t.TypeNamespace else ""
    return (ns + "." if ns else "") + str(t.TypeName)


method_owner = {}
field_owner = {}
for i, t in enumerate(types):
    for m in t.MethodList:
        method_owner[m.row_index] = tname(t)
    for f in t.FieldList:
        field_owner[f.row_index] = tname(t)


def method_full(idx):
    m = methods[idx - 1]
    return f"{method_owner.get(idx, '?')}::{m.Name}"


def memberref_full(idx):
    r = md.MemberRef.rows[idx - 1]
    cls = r.Class.row
    owner = "?"
    if cls is not None:
        if hasattr(cls, "TypeName"):
            owner = str(cls.TypeName)
    return f"{owner}::{r.Name}"


def resolve_token(tok):
    table = tok >> 24
    idx = tok & 0xFFFFFF
    if table == 0x06:
        return method_full(idx)
    if table == 0x0A:
        return memberref_full(idx)
    if table == 0x2B:
        ms = md.MethodSpec.rows[idx - 1]
        inner = ms.Method
        return f"spec:{inner.row_index if inner else '?'}"
    return None


ONE_BYTE_OPERAND = {
    0x0E: 1, 0x0F: 1, 0x10: 1, 0x11: 1, 0x12: 1, 0x13: 1, 0x1F: 1,
    0x2B: 1, 0x2C: 1, 0x2D: 1, 0x2E: 1, 0x2F: 1, 0x30: 1, 0x31: 1, 0x32: 1,
    0x33: 1, 0x34: 1, 0x35: 1, 0x36: 1, 0x37: 1, 0xDE: 1,
    0x20: 4, 0x22: 4, 0x21: 8, 0x23: 8,
    0x27: 4, 0x28: 4, 0x29: 4,
    0x38: 4, 0x39: 4, 0x3A: 4, 0x3B: 4, 0x3C: 4, 0x3D: 4, 0x3E: 4, 0x3F: 4,
    0x40: 4, 0x41: 4, 0x42: 4, 0x43: 4, 0x44: 4, 0xDD: 4,
    0x6F: 4, 0x70: 4, 0x71: 4, 0x72: 4, 0x73: 4, 0x74: 4, 0x75: 4, 0x79: 4,
    0x7B: 4, 0x7C: 4, 0x7D: 4, 0x7E: 4, 0x7F: 4, 0x80: 4, 0x81: 4,
    0x8C: 4, 0x8D: 4, 0x8F: 4, 0xA3: 4, 0xA4: 4, 0xA5: 4, 0xC2: 4, 0xC6: 4, 0xD0: 4, 0xD1: 4,
}
TWO_BYTE_OPERAND = {0x06: 4, 0x07: 4, 0x09: 2, 0x0A: 2, 0x0B: 2, 0x0C: 2, 0x0D: 2, 0x0E: 2,
                    0x12: 1, 0x15: 4, 0x16: 4, 0x19: 1, 0x1C: 4, 0x1D: 0}


def method_body(m):
    if not m.Rva:
        return b""
    off = pe.get_offset_from_rva(m.Rva)
    data = pe.__data__
    hdr = data[off]
    if hdr & 0x3 == 0x2:
        size = hdr >> 2
        return bytes(data[off + 1: off + 1 + size])
    flags = int.from_bytes(data[off:off + 2], "little")
    hsize = (flags >> 12) * 4
    size = int.from_bytes(data[off + 4:off + 8], "little")
    return bytes(data[off + hsize: off + hsize + size])


def calls_in(m):
    code = method_body(m)
    i = 0
    out = []
    while i < len(code):
        op = code[i]
        i += 1
        if op == 0xFE:
            op2 = code[i]
            i += 1
            n = TWO_BYTE_OPERAND.get(op2, 0)
            if op2 in (0x06, 0x07):
                tok = int.from_bytes(code[i:i + 4], "little")
                out.append(tok)
            i += n
            continue
        if op == 0x45:
            cnt = int.from_bytes(code[i:i + 4], "little")
            i += 4 + 4 * cnt
            continue
        n = ONE_BYTE_OPERAND.get(op, 0)
        if op in (0x28, 0x6F, 0x73, 0x27):
            tok = int.from_bytes(code[i:i + 4], "little")
            out.append(tok)
        i += n
    return out


def build_callgraph():
    callers = defaultdict(set)
    for idx, m in enumerate(methods, start=1):
        caller = method_full(idx)
        for tok in calls_in(m):
            try:
                target = resolve_token(tok)
            except Exception:
                target = None
            if target:
                callers[target].add(caller)
    return callers


def cmd_type(name):
    for t in types:
        if str(t.TypeName) == name:
            print(f"== {tname(t)} : {getattr(t.Extends.row, 'TypeName', '?') if t.Extends and t.Extends.row else ''}")
            for f in t.FieldList:
                print("  F", f.row.Name)
            for m in t.MethodList:
                print("  M", m.row.Name)


def cmd_callers(substr):
    cg = build_callgraph()
    for target, cs in sorted(cg.items()):
        if substr in target:
            print(f"{target}  <=")
            for c in sorted(cs):
                print("     ", c)


def cmd_find(substr):
    for t in types:
        n = tname(t)
        if substr.lower() in n.lower() and "<" not in n:
            print(n, f"({len(t.MethodList)} methods)")


def cmd_refs(_):
    for r in md.AssemblyRef.rows:
        print(r.Name, f"{r.MajorVersion}.{r.MinorVersion}")


if __name__ == "__main__":
    cmd = sys.argv[1]
    for arg in sys.argv[2:]:
        {"type": cmd_type, "callers": cmd_callers, "find": cmd_find, "refs": cmd_refs}[cmd](arg)
