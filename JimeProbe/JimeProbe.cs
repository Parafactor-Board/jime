using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Text;
using BepInEx;
using HarmonyLib;
using UnityEngine;

namespace JimeProbe
{
    [BepInPlugin("hu.gyuruk.jimeprobe", "JiME Probe", "0.1.0")]
    public class Plugin : BaseUnityPlugin
    {
        static StreamWriter _out;
        static readonly object _lock = new object();
        static readonly Dictionary<string, int> _callCounts = new Dictionary<string, int>();
        static readonly Dictionary<string, string> _seenLocalization = new Dictionary<string, string>();
        static readonly Dictionary<int, string> _lastLabelText = new Dictionary<int, string>();
        static object _lastPhase;
        static Harmony _harmony;

        const int MaxCallsPerMethod = 300;

        static readonly string[] GenericTypes =
        {
            "FFG.JIME.Tile",
            "FFG.JIME.MapTileManager",
            "FFG.JIME.Section",
            "FFG.JIME.GameNode",
            "FFG.JIME.EnemyGroup",
            "FFG.JIME.UIThreatMeter",
            "FFG.JIME.GameController",
            "FFG.JIME.Hero",
        };

        static readonly HashSet<string> SkippedMethods = new HashSet<string>
        {
            "Update", "LateUpdate", "FixedUpdate", "OnGUI", "OnValidate", "Awake", "OnDestroy",
            "get_Bounds", "get_BoundingSphere", "GetHex", "GetSpace", "GetSpaceCount", "GetEdge",
            "IndexOf", "Overlaps", "RecalculateBounds", "GetXPositionOnTracker", "UpdateMarkerPositions",
            "SetFillPercentage", "GetPercentage", "Contains", "ClampToBounds", "GetClosestPosition",
            "CalculateBounds", "CalculateBoundingSphere", "GetVisibleBounds", "GetVisibleBoundingSphere",
            "get_SharedMaterial", "get_LocalOutsideEdges", "GetOutsideEdges", "CalculateLocalOutsideEdges",
            "CoroutineTweenSepia", "CoroutineTweenAlpha", "SyncSepiaTone", "get_CurrentCamera",
        };

        void Awake()
        {
            string path = Path.Combine(Paths.BepInExRootPath, "jime_probe.jsonl");
            _out = new StreamWriter(path, true, new UTF8Encoding(false));
            _out.AutoFlush = true;
            Write("probe_start", "\"path\":" + Json(path));

            _harmony = new Harmony("hu.gyuruk.jimeprobe");
            PatchSpecific();
            PatchGenericTypes();
            PatchActions();
            Logger.LogInfo("JiME Probe aktiv, naplo: " + path);
        }

        void PatchSpecific()
        {
            TryPatch("UILabel", "set_text", null, "UILabelSetTextPostfix");
            TryPatch("Localization", "Get", null, "LocalizationGetPostfix");
            TryPatch("FFG.JIME.Actions.DisplayMessageBase", "BeginDisplayMessage", "DisplayMessagePrefix", null);
            TryPatch("FFG.JIME.Actions.DisplayMessageBase", "LogMessage", "DisplayMessageLogPrefix", null);
            TryPatch("FFG.JIME.GameController", "Update", null, "GameControllerUpdatePostfix");
        }

        void TryPatch(string typeName, string methodName, string prefix, string postfix)
        {
            Type t = AccessTools.TypeByName(typeName);
            if (t == null)
            {
                Write("patch_error", "\"type\":" + Json(typeName) + ",\"error\":\"type not found\"");
                return;
            }
            foreach (MethodInfo m in t.GetMethods(BindingFlags.Instance | BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.DeclaredOnly))
            {
                if (m.Name != methodName || m.IsAbstract || m.ContainsGenericParameters) continue;
                try
                {
                    _harmony.Patch(m,
                        prefix == null ? null : new HarmonyMethod(typeof(Plugin).GetMethod(prefix, BindingFlags.Static | BindingFlags.NonPublic)),
                        postfix == null ? null : new HarmonyMethod(typeof(Plugin).GetMethod(postfix, BindingFlags.Static | BindingFlags.NonPublic)));
                    Write("patched", "\"method\":" + Json(typeName + "::" + Signature(m)));
                }
                catch (Exception e)
                {
                    Write("patch_error", "\"method\":" + Json(typeName + "::" + m.Name) + ",\"error\":" + Json(e.Message));
                }
            }
        }

        void PatchGenericTypes()
        {
            HarmonyMethod post = new HarmonyMethod(typeof(Plugin).GetMethod("GenericPostfix", BindingFlags.Static | BindingFlags.NonPublic));
            HarmonyMethod postVoid = new HarmonyMethod(typeof(Plugin).GetMethod("GenericPostfixVoid", BindingFlags.Static | BindingFlags.NonPublic));
            foreach (string typeName in GenericTypes)
            {
                Type t = AccessTools.TypeByName(typeName);
                if (t == null)
                {
                    Write("patch_error", "\"type\":" + Json(typeName) + ",\"error\":\"type not found\"");
                    continue;
                }
                int count = 0;
                foreach (MethodInfo m in t.GetMethods(BindingFlags.Instance | BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.DeclaredOnly))
                {
                    if (!IsPatchable(m)) continue;
                    try { _harmony.Patch(m, null, m.ReturnType == typeof(void) ? postVoid : post); count++; }
                    catch (Exception e) { Write("patch_error", "\"method\":" + Json(typeName + "::" + m.Name) + ",\"error\":" + Json(e.Message)); }
                }
                Write("patched_type", "\"type\":" + Json(typeName) + ",\"methods\":" + count);
            }
        }

        void PatchActions()
        {
            Type baseAction = AccessTools.TypeByName("HutongGames.PlayMaker.FsmStateAction");
            Type sample = AccessTools.TypeByName("FFG.JIME.Actions.SaveGame");
            if (baseAction == null || sample == null)
            {
                Write("patch_error", "\"type\":\"FFG.JIME.Actions\",\"error\":\"not found\"");
                return;
            }
            HarmonyMethod post = new HarmonyMethod(typeof(Plugin).GetMethod("ActionOnEnterPostfix", BindingFlags.Static | BindingFlags.NonPublic));
            int count = 0;
            foreach (Type t in sample.Assembly.GetTypes())
            {
                if (t.Namespace != "FFG.JIME.Actions" || t.IsAbstract || !baseAction.IsAssignableFrom(t)) continue;
                MethodInfo m = t.GetMethod("OnEnter", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.DeclaredOnly);
                if (m == null) continue;
                try { _harmony.Patch(m, null, post); count++; }
                catch (Exception e) { Write("patch_error", "\"method\":" + Json(t.Name + "::OnEnter") + ",\"error\":" + Json(e.Message)); }
            }
            Write("patched_actions", "\"count\":" + count);
        }

        static bool IsPatchable(MethodInfo m)
        {
            if (m.IsAbstract || m.ContainsGenericParameters || m.IsGenericMethod) return false;
            if (m.GetMethodBody() == null) return false;
            if (SkippedMethods.Contains(m.Name)) return false;
            if (m.Name.StartsWith("get_") && m.GetParameters().Length == 0 && m.Name != "get_IsExplored" && m.Name != "get_IsVisible") return false;
            if (m.Name.StartsWith("<")) return false;
            return true;
        }

        // ---------- patches ----------

        static void GenericPostfixVoid(MethodBase __originalMethod, object __instance, object[] __args)
        {
            GenericPostfix(__originalMethod, __instance, __args, null);
        }

        static void GenericPostfix(MethodBase __originalMethod, object __instance, object[] __args, object __result)
        {
            try
            {
                if (__originalMethod.Name == "get_IsExplored" || __originalMethod.Name == "get_IsVisible") return;
                string key = __originalMethod.DeclaringType.Name + "::" + __originalMethod.Name;
                if (!Allow(key)) return;

                StringBuilder sb = new StringBuilder();
                sb.Append("\"method\":").Append(Json(key));
                sb.Append(",\"args\":").Append(DumpArgs(__originalMethod, __args));
                MethodInfo mi = __originalMethod as MethodInfo;
                if (mi != null && mi.ReturnType != typeof(void) && !typeof(IEnumerator).IsAssignableFrom(mi.ReturnType))
                    sb.Append(",\"result\":").Append(Json(Format(__result, 0)));
                if (__instance != null)
                    sb.Append(",\"instance\":").Append(DumpObject(__instance));
                Write("call", sb.ToString());
            }
            catch (Exception e) { Write("probe_error", "\"where\":\"generic\",\"error\":" + Json(e.Message)); }
        }

        static void UILabelSetTextPostfix(object __instance, string value)
        {
            try
            {
                if (string.IsNullOrEmpty(value) || value.Length < 2) return;
                UnityEngine.Object uo = __instance as UnityEngine.Object;
                int id = uo != null ? uo.GetInstanceID() : 0;
                string last;
                if (_lastLabelText.TryGetValue(id, out last) && last == value) return;
                _lastLabelText[id] = value;
                Component c = __instance as Component;
                Write("label", "\"path\":" + Json(c != null ? HierarchyPath(c.transform) : "?") + ",\"text\":" + Json(value));
            }
            catch (Exception e) { Write("probe_error", "\"where\":\"label\",\"error\":" + Json(e.Message)); }
        }

        static void LocalizationGetPostfix(object[] __args, string __result)
        {
            try
            {
                if (__args == null || __args.Length == 0) return;
                string k = __args[0] as string;
                if (k == null || __result == null) return;
                string prev;
                if (_seenLocalization.TryGetValue(k, out prev) && prev == __result) return;
                _seenLocalization[k] = __result;
                Write("loc", "\"key\":" + Json(k) + ",\"text\":" + Json(__result));
            }
            catch (Exception e) { Write("probe_error", "\"where\":\"loc\",\"error\":" + Json(e.Message)); }
        }

        static void DisplayMessagePrefix(object __instance)
        {
            try { Write("message", "\"action\":" + Json(__instance.GetType().Name) + ",\"data\":" + DumpObject(__instance)); }
            catch (Exception e) { Write("probe_error", "\"where\":\"message\",\"error\":" + Json(e.Message)); }
        }

        static void DisplayMessageLogPrefix(object __instance, object[] __args)
        {
            try { Write("message_log", "\"action\":" + Json(__instance.GetType().Name) + ",\"args\":" + DumpArgsRaw(__args)); }
            catch (Exception e) { Write("probe_error", "\"where\":\"message_log\",\"error\":" + Json(e.Message)); }
        }

        static void ActionOnEnterPostfix(object __instance)
        {
            try
            {
                string key = "action::" + __instance.GetType().Name;
                if (!Allow(key)) return;
                Write("action", "\"action\":" + Json(__instance.GetType().Name) + ",\"data\":" + DumpObject(__instance));
            }
            catch (Exception e) { Write("probe_error", "\"where\":\"action\",\"error\":" + Json(e.Message)); }
        }

        static void GameControllerUpdatePostfix(object __instance)
        {
            try
            {
                object phase = Traverse.Create(__instance).Field("_curPhase").GetValue();
                if (object.Equals(phase, _lastPhase)) return;
                _lastPhase = phase;
                Write("phase", "\"phase\":" + Json(Format(phase, 0)));
            }
            catch (Exception) { }
        }

        // ---------- helpers ----------

        static bool Allow(string key)
        {
            lock (_lock)
            {
                int n;
                _callCounts.TryGetValue(key, out n);
                n++;
                _callCounts[key] = n;
                if (n == MaxCallsPerMethod) Write("rate_limited", "\"key\":" + Json(key));
                return n <= MaxCallsPerMethod;
            }
        }

        static string Signature(MethodBase m)
        {
            List<string> ps = new List<string>();
            foreach (ParameterInfo p in m.GetParameters()) ps.Add(p.ParameterType.Name + " " + p.Name);
            return m.Name + "(" + string.Join(", ", ps.ToArray()) + ")";
        }

        static string DumpArgs(MethodBase m, object[] args)
        {
            if (args == null || args.Length == 0) return "{}";
            ParameterInfo[] ps = m.GetParameters();
            StringBuilder sb = new StringBuilder("{");
            for (int i = 0; i < args.Length; i++)
            {
                if (i > 0) sb.Append(',');
                string name = i < ps.Length ? ps[i].Name : ("arg" + i);
                sb.Append(Json(name)).Append(':').Append(Json(Format(args[i], 1)));
            }
            return sb.Append('}').ToString();
        }

        static string DumpArgsRaw(object[] args)
        {
            if (args == null) return "[]";
            StringBuilder sb = new StringBuilder("[");
            for (int i = 0; i < args.Length; i++)
            {
                if (i > 0) sb.Append(',');
                sb.Append(Json(Format(args[i], 1)));
            }
            return sb.Append(']').ToString();
        }

        static string DumpObject(object o)
        {
            StringBuilder sb = new StringBuilder("{");
            sb.Append("\"_type\":").Append(Json(o.GetType().FullName));
            Component c = o as Component;
            if (c != null)
            {
                sb.Append(",\"_go\":").Append(Json(c.gameObject.name));
                sb.Append(",\"_pos\":").Append(Json(c.transform.position.ToString("F3")));
                sb.Append(",\"_rot\":").Append(Json(c.transform.eulerAngles.ToString("F1")));
                sb.Append(",\"_active\":").Append(c.gameObject.activeInHierarchy ? "true" : "false");
            }
            Type t = o.GetType();
            while (t != null && t != typeof(MonoBehaviour) && t != typeof(Component) && t != typeof(UnityEngine.Object) && t != typeof(object) && t.Name != "FsmStateAction")
            {
                foreach (FieldInfo f in t.GetFields(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.DeclaredOnly))
                {
                    if (f.Name.Contains("k__BackingField") || f.Name.StartsWith("<")) continue;
                    object v;
                    try { v = f.GetValue(o); } catch { continue; }
                    sb.Append(',').Append(Json(f.Name)).Append(':').Append(Json(Format(v, 1)));
                }
                t = t.BaseType;
            }
            return sb.Append('}').ToString();
        }

        static string Format(object v, int depth)
        {
            if (v == null) return "null";
            UnityEngine.Object uo = v as UnityEngine.Object;
            if (uo != null)
            {
                Component c = uo as Component;
                if (c != null) return c.GetType().Name + ":" + c.gameObject.name + "@" + c.transform.position.ToString("F2");
                return uo.GetType().Name + ":" + uo.name;
            }
            if (v is UnityEngine.Object) return "destroyed";
            string s = v as string;
            if (s != null) return Truncate(s, 2000);
            Type t = v.GetType();
            if (t.IsPrimitive || t.IsEnum || v is decimal) return v.ToString();
            if (v is Vector3) return ((Vector3)v).ToString("F3");
            if (v is Vector2) return ((Vector2)v).ToString("F3");
            if (v is Quaternion) return ((Quaternion)v).eulerAngles.ToString("F1");
            IEnumerable e = v as IEnumerable;
            if (e != null)
            {
                List<string> items = new List<string>();
                int n = 0;
                foreach (object item in e)
                {
                    if (n < 12) items.Add(depth > 0 ? Format(item, depth - 1) : (item == null ? "null" : item.GetType().Name));
                    n++;
                }
                return t.Name + "[" + n + "]{" + string.Join("; ", items.ToArray()) + (n > 12 ? "; ..." : "") + "}";
            }
            string str;
            try { str = v.ToString(); } catch { str = "?"; }
            if (str == t.FullName && depth > 0) return t.Name + ShallowFields(v);
            return Truncate(t.Name + "=" + str, 2000);
        }

        static string ShallowFields(object v)
        {
            List<string> parts = new List<string>();
            foreach (FieldInfo f in v.GetType().GetFields(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic))
            {
                if (parts.Count >= 15) { parts.Add("..."); break; }
                object fv;
                try { fv = f.GetValue(v); } catch { continue; }
                parts.Add(f.Name + "=" + Format(fv, 0));
            }
            return "{" + string.Join(", ", parts.ToArray()) + "}";
        }

        static string HierarchyPath(Transform t)
        {
            List<string> names = new List<string>();
            while (t != null && names.Count < 6) { names.Add(t.name); t = t.parent; }
            names.Reverse();
            return string.Join("/", names.ToArray());
        }

        static string Truncate(string s, int max)
        {
            return s.Length <= max ? s : s.Substring(0, max) + "...";
        }

        static void Write(string kind, string body)
        {
            lock (_lock)
            {
                if (_out == null) return;
                _out.WriteLine("{\"t\":" + Json(DateTime.Now.ToString("HH:mm:ss.fff")) + ",\"frame\":" + Time.frameCount + ",\"kind\":" + Json(kind) + (body.Length > 0 ? "," + body : "") + "}");
            }
        }

        static string Json(string s)
        {
            if (s == null) return "null";
            StringBuilder sb = new StringBuilder("\"");
            foreach (char ch in s)
            {
                switch (ch)
                {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (ch < 0x20) sb.Append("\\u").Append(((int)ch).ToString("x4"));
                        else sb.Append(ch);
                        break;
                }
            }
            return sb.Append('"').ToString();
        }
    }
}
