using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using BepInEx;
using HarmonyLib;
using UnityEngine;

namespace JimeBridge
{
    [BepInPlugin("hu.gyuruk.jimebridge", "JiME Bridge", "1.3.0")]
    public class Plugin : BaseUnityPlugin
    {
        const BindingFlags All = BindingFlags.Instance | BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic;
        const BindingFlags Declared = All | BindingFlags.DeclaredOnly;

        static StreamWriter _out;
        static readonly object _lock = new object();
        static long _seq;
        static Harmony _harmony;

        static readonly Dictionary<int, string> _lastLabelText = new Dictionary<int, string>();
        static readonly Dictionary<int, string> _lastTileState = new Dictionary<int, string>();
        static readonly HashSet<int> _tilesWithGeometry = new HashSet<int>();
        static readonly HashSet<int> _tilesWithArt = new HashSet<int>();
        static readonly Dictionary<int, string> _lastEnemyState = new Dictionary<int, string>();
        static string _lastPhase;
        static string _lastThreat;
        static string _lastRoster;
        static float _nextRosterCheck;
        static Type _adventureType;
        static UnityEngine.Object _adventure;

        // The narrator creates this file while its map window is open; the players then lay the tiles from that map.
        const string AutoContinueFlag = "auto_tile_continue.flag";
        const float AutoContinueDelay = 0.8f;
        const float AutoContinueTimeout = 3f;
        static readonly System.Text.RegularExpressions.Regex PlainTilePlacement =
            new System.Text.RegularExpressions.Regex(
                "^((Helyezd le a \\w+ lapk\u00e1t a jelzett m\u00f3don|Helyezz le felfedez\u00e9sjelz\u0151ket)\\."
                + "|Az utaz\u00e1sod folytat\u00f3dik(\\.\\.\\.|\u2026))$");
        static string _autoContinuePath;
        static Component _pendingLabel;
        static string _pendingText;
        static float _pendingAt;

        void Awake()
        {
            string dir = Path.Combine(Paths.BepInExRootPath, "jime_events");
            Directory.CreateDirectory(dir);
            string session = DateTime.Now.ToString("yyyyMMdd_HHmmss");
            string path = Path.Combine(dir, "events_" + session + ".jsonl");
            _out = new StreamWriter(new FileStream(path, FileMode.Append, FileAccess.Write, FileShare.ReadWrite), new UTF8Encoding(false));
            _out.AutoFlush = true;
            _autoContinuePath = Path.Combine(dir, AutoContinueFlag);

            Emit("session_start", new J()
                .S("session", session)
                .S("game_version", Application.version)
                .S("unity_version", Application.unityVersion)
                .S("plugin_version", "1.3.0"));

            _harmony = new Harmony("hu.gyuruk.jimebridge");
            _adventureType = AccessTools.TypeByName("FFG.JIME.Adventure");

            Patch("FFG.JIME.Tile", "SetVisibility", "TilePostfix");
            Patch("FFG.JIME.Tile", "SetSepiaTone", "TilePostfix");
            Patch("FFG.JIME.Tile", "SetExploreState", "TilePostfix");
            Patch("FFG.JIME.MapTileManager", "ResetTiles", "MapResetPostfix");

            Patch("FFG.JIME.GameNode", "OnReveal", "NodeRevealPostfix");
            Patch("FFG.JIME.GameNode", "OnHide", "NodeHidePostfix");
            Patch("FFG.JIME.GameNode", "OnNodeClicked", "NodeClickPostfix");

            Patch("FFG.JIME.EnemyGroup", "AddToTracker", "EnemyPostfix");
            Patch("FFG.JIME.EnemyGroup", "SetUnitHealth", "EnemyPostfix");
            Patch("FFG.JIME.EnemyGroup", "set_SpaceStart", "EnemyPostfix");
            Patch("FFG.JIME.EnemyGroup", "SetActivated", "EnemyPostfix");
            Patch("FFG.JIME.EnemyGroup", "Refresh", "EnemyPostfix");
            Patch("FFG.JIME.EnemyGroup", "HealGroup", "EnemyPostfix");
            Patch("FFG.JIME.EnemyGroup", "ApplyBonus", "EnemyPostfix");
            Patch("FFG.JIME.EnemyGroup", "DefeatGroup", "EnemyDefeatPostfix");

            Patch("FFG.JIME.UIThreatMeter", "SetThreat", "ThreatPostfix");
            Patch("FFG.JIME.UIThreatMeter", "SetMaxThreat", "ThreatPostfix");

            Patch("FFG.JIME.GameController", "Update", "GameControllerUpdatePostfix");
            Patch("FFG.JIME.GameController", "EndRound", "EndRoundPostfix");
            Patch("FFG.JIME.GameController", "ResetGameState", "GameResetPostfix");
            Patch("FFG.JIME.Adventure", "BeginAdventure", "AdventureStartPostfix");
            Patch("FFG.JIME.Battleboard.BBVisuals", "SetBoardVisibility", "BoardVisibilityPostfix");

            Patch("FFG.JIME.Hero", "set_Status", "HeroPostfix");
            Patch("FFG.JIME.Hero", "set_Corruption", "HeroPostfix");
            Patch("FFG.JIME.Hero", "set_LastStandDifficulty", "HeroPostfix");

            Patch("UILabel", "set_text", "LabelPostfix");

            PatchScriptActions();
            Logger.LogInfo("JiME Bridge aktiv: " + path);
        }

        // ---------------- patching ----------------

        void Patch(string typeName, string methodName, string postfix)
        {
            Type t = AccessTools.TypeByName(typeName);
            if (t == null) { EmitError("type not found: " + typeName); return; }
            HarmonyMethod hm = new HarmonyMethod(typeof(Plugin).GetMethod(postfix, BindingFlags.Static | BindingFlags.NonPublic));
            int n = 0;
            foreach (MethodInfo m in t.GetMethods(Declared))
            {
                if (m.Name != methodName || m.IsAbstract || m.ContainsGenericParameters) continue;
                try { _harmony.Patch(m, null, hm); n++; }
                catch (Exception e) { EmitError("patch " + typeName + "::" + methodName + ": " + e.Message); }
            }
            if (n == 0) EmitError("method not found: " + typeName + "::" + methodName);
        }

        void PatchScriptActions()
        {
            Type baseAction = AccessTools.TypeByName("HutongGames.PlayMaker.FsmStateAction");
            Type sample = AccessTools.TypeByName("FFG.JIME.Actions.SaveGame");
            if (baseAction == null || sample == null) { EmitError("PlayMaker actions not found"); return; }
            HarmonyMethod enter = new HarmonyMethod(typeof(Plugin).GetMethod("ScriptPostfix", BindingFlags.Static | BindingFlags.NonPublic));
            HarmonyMethod answer = new HarmonyMethod(typeof(Plugin).GetMethod("AnswerPostfix", BindingFlags.Static | BindingFlags.NonPublic));
            foreach (Type t in sample.Assembly.GetTypes())
            {
                if (t.Namespace != "FFG.JIME.Actions" || !baseAction.IsAssignableFrom(t)) continue;
                foreach (MethodInfo m in t.GetMethods(Declared))
                {
                    if (m.IsAbstract || m.ContainsGenericParameters || m.GetMethodBody() == null) continue;
                    HarmonyMethod hm = null;
                    if (m.Name == "OnEnter" && !t.IsAbstract) hm = enter;
                    else if (m.Name == "OnChoice" || m.Name == "OnResult" || m.Name == "OnValueChanged") hm = answer;
                    if (hm == null) continue;
                    try { _harmony.Patch(m, null, hm); }
                    catch (Exception e) { EmitError("patch " + t.Name + "::" + m.Name + ": " + e.Message); }
                }
            }
        }

        // ---------------- tiles ----------------

        static void TilePostfix(object __instance)
        {
            Guard("tile", delegate
            {
                Component c = (Component)__instance;
                int id = c.GetInstanceID();
                J j = new J()
                    .S("code", c.gameObject.name)
                    .I("id", id)
                    .Raw("pos", Vec(c.transform.position))
                    .F("rot", c.transform.eulerAngles.z)
                    .O("local_rotations", Field(__instance, "LocalRotations"))
                    .S("section", Name(Field(__instance, "Section")))
                    .O("visible", Prop(__instance, "IsVisible"))
                    .O("explored", Prop(__instance, "IsExplored"));

                string state = j.ToString();
                string last;
                if (_lastTileState.TryGetValue(id, out last) && last == state) return;
                _lastTileState[id] = state;

                if (_tilesWithGeometry.Add(id))
                {
                    j.Raw("spaces", ComponentList(Field(__instance, "Spaces")));
                    j.Raw("hexes", LocalPoints(c.transform, Field(__instance, "Hexes")));
                }
                if (!_tilesWithArt.Contains(id))
                {
                    string art = TileArt(c);
                    if (art != null) { _tilesWithArt.Add(id); j.Raw("art", art); }
                }
                Emit("tile", j);
            });
        }

        // Tile hexes relative to the tile transform, so they stay valid when the tile is moved/rotated later.
        static string LocalPoints(Transform origin, object list)
        {
            IEnumerable e = list as IEnumerable;
            if (e == null) return "null";
            StringBuilder sb = new StringBuilder("[");
            bool first = true;
            foreach (object item in e)
            {
                Component hc = item as Component;
                if (hc == null) continue;
                if (!first) sb.Append(',');
                first = false;
                sb.Append(Vec(origin.InverseTransformPoint(hc.transform.position)));
            }
            return sb.Append(']').ToString();
        }

        // Texture name + a few mesh vertices (tile-local x,y) with their UVs: enough to place the tile art exactly.
        static string TileArt(Component tile)
        {
            Transform origin = tile.transform;
            foreach (Renderer r in tile.GetComponentsInChildren<Renderer>(true))
            {
                Material m = r.sharedMaterial;
                Texture tex = m != null ? m.mainTexture : null;
                if (tex == null && m != null)
                    foreach (string p in m.GetTexturePropertyNames())
                    {
                        Texture t = m.GetTexture(p);
                        if (t != null && t.name.StartsWith("Tile", StringComparison.Ordinal)) { tex = t; break; }
                    }
                if (tex == null || !tex.name.StartsWith("Tile", StringComparison.Ordinal)) continue;
                J art = new J().S("texture", tex.name).S("renderer", r.gameObject.name);
                MeshFilter mf = r.GetComponent<MeshFilter>();
                Mesh mesh = mf != null ? mf.sharedMesh : null;
                if (mesh != null && mesh.isReadable)
                {
                    Vector3[] v = mesh.vertices;
                    Vector2[] uv = mesh.uv;
                    if (v.Length > 0 && uv.Length == v.Length)
                    {
                        int[] pick = new int[4];
                        for (int i = 1; i < v.Length; i++)
                        {
                            if (uv[i].x < uv[pick[0]].x) pick[0] = i;
                            if (uv[i].x > uv[pick[1]].x) pick[1] = i;
                            if (uv[i].y < uv[pick[2]].y) pick[2] = i;
                            if (uv[i].y > uv[pick[3]].y) pick[3] = i;
                        }
                        StringBuilder sb = new StringBuilder("[");
                        for (int k = 0; k < pick.Length; k++)
                        {
                            Vector3 lp = origin.InverseTransformPoint(r.transform.TransformPoint(v[pick[k]]));
                            if (k > 0) sb.Append(',');
                            sb.Append('[').Append(Num(lp.x)).Append(',').Append(Num(lp.y)).Append(',')
                              .Append(Num(uv[pick[k]].x)).Append(',').Append(Num(uv[pick[k]].y)).Append(']');
                        }
                        art.Raw("uv_points", sb.Append(']').ToString());
                    }
                }
                Bounds b = r.bounds;
                Vector3 bmin = origin.InverseTransformPoint(b.min), bmax = origin.InverseTransformPoint(b.max);
                art.Raw("local_bounds", "[" + Num(bmin.x) + "," + Num(bmin.y) + "," + Num(bmax.x) + "," + Num(bmax.y) + "]");
                return art.ToString();
            }
            return null;
        }

        static void MapResetPostfix()
        {
            Guard("map_reset", delegate
            {
                _lastTileState.Clear();
                _tilesWithGeometry.Clear();
                _tilesWithArt.Clear();
                Emit("map_reset", new J());
            });
        }

        // ---------------- tokens ----------------

        static J NodeJson(object node)
        {
            Component c = (Component)node;
            object space = Field(node, "Space");
            string spaceName = Name(space);
            return new J()
                .I("id", c.GetInstanceID())
                .S("name", c.gameObject.name)
                .S("node_type", Str(Field(node, "NodeType")))
                .S("token_type", Str(Field(node, "Token3DType")))
                .O("encounter_id", Field(node, "EncounterId"))
                .O("terrain_id", Field(node, "TerrainId"))
                .O("unique", Field(node, "IsUnique"))
                .S("space", spaceName)
                .S("tile", TileFromSpace(spaceName))
                .Raw("pos", Vec(c.transform.position))
                .F("rot", c.transform.eulerAngles.z);
        }

        static void NodeRevealPostfix(object __instance)
        {
            Guard("token", delegate { Emit("token", NodeJson(__instance).B("visible", true)); });
        }

        static void NodeHidePostfix(object __instance)
        {
            Guard("token", delegate { Emit("token", NodeJson(__instance).B("visible", false)); });
        }

        static void NodeClickPostfix(object __instance)
        {
            Guard("token_click", delegate { Emit("token_click", NodeJson(__instance)); });
        }

        // ---------------- enemies ----------------

        static J EnemyJson(object group)
        {
            Component c = (Component)group;
            object space = Prop(group, "SpaceStart");
            string spaceName = Name(space);
            Component sc = space as Component;
            object name = null;
            try { name = Call(group, "GetEnemyName", false, false, false); } catch { }
            return new J()
                .I("id", c.GetInstanceID())
                .S("key", c.gameObject.name)
                .S("model", Name(Field(group, "Model")))
                .S("name", Str(name))
                .Raw("health", ValueJson(Field(group, "_unitHealth")))
                .O("units_remaining", Prop(group, "UnitsRemaining"))
                .O("unit_start_count", Field(group, "_unitStartCount"))
                .O("exhausted", Field(group, "_isExhausted"))
                .O("elite", Prop(group, "IsElite"))
                .O("ranged", Prop(group, "IsRanged"))
                .O("named", Prop(group, "IsNamedEnemy"))
                .S("space", spaceName)
                .S("tile", TileFromSpace(spaceName))
                .Raw("pos", sc != null ? Vec(sc.transform.position) : "null");
        }

        static void EnemyPostfix(object __instance)
        {
            Guard("enemy", delegate
            {
                J j = EnemyJson(__instance).S("status", "active");
                int id = ((Component)__instance).GetInstanceID();
                string state = j.ToString();
                string last;
                if (_lastEnemyState.TryGetValue(id, out last) && last == state) return;
                _lastEnemyState[id] = state;
                Emit("enemy", j);
            });
        }

        static void EnemyDefeatPostfix(object __instance)
        {
            Guard("enemy", delegate
            {
                _lastEnemyState.Remove(((Component)__instance).GetInstanceID());
                Emit("enemy", EnemyJson(__instance).S("status", "defeated"));
            });
        }

        static void CheckEnemyRoster()
        {
            if (_adventureType == null) return;
            if (_adventure == null) _adventure = UnityEngine.Object.FindObjectOfType(_adventureType);
            if (_adventure == null) { if (_lastRoster != null) { _lastRoster = null; } return; }
            IEnumerable inPlay = Field(_adventure, "EnemiesInPlay") as IEnumerable;
            if (inPlay == null) return;
            List<string> ids = new List<string>();
            foreach (string listName in new[] { "EnemiesInPlay", "PendingEnemiesToAdd" })
            {
                IEnumerable list = Field(_adventure, listName) as IEnumerable;
                if (list == null) continue;
                foreach (object g in list)
                {
                    Component c = g as Component;
                    if (c != null) ids.Add(c.GetInstanceID().ToString(CultureInfo.InvariantCulture));
                }
            }
            ids.Sort();
            string roster = "[" + string.Join(",", ids.ToArray()) + "]";
            if (roster == _lastRoster) return;
            _lastRoster = roster;
            Emit("enemy_roster", new J().Raw("ids", roster));
        }

        // ---------------- game state ----------------

        static void ThreatPostfix(object __instance)
        {
            Guard("threat", delegate
            {
                J j = new J()
                    .O("value", Field(__instance, "_targetThreat"))
                    .O("max", Field(__instance, "_maxThreat"));
                string s = j.ToString();
                if (s == _lastThreat) return;
                _lastThreat = s;
                Emit("threat", j);
            });
        }

        static void GameControllerUpdatePostfix(object __instance)
        {
            try
            {
                string phase = Str(Field(__instance, "_curPhase"));
                if (phase != _lastPhase)
                {
                    _lastPhase = phase;
                    Emit("phase", new J().S("phase", phase));
                }
                if (Time.unscaledTime >= _nextRosterCheck)
                {
                    _nextRosterCheck = Time.unscaledTime + 0.5f;
                    CheckEnemyRoster();
                }
                Guard("auto_continue", TickAutoContinue);
            }
            catch (Exception) { }
        }

        static void EndRoundPostfix()
        {
            Guard("end_round", delegate { Emit("end_round", new J()); });
        }

        static void GameResetPostfix()
        {
            Guard("game_reset", delegate
            {
                _lastTileState.Clear();
                _tilesWithGeometry.Clear();
                _tilesWithArt.Clear();
                _lastEnemyState.Clear();
                _lastThreat = null;
                _lastRoster = null;
                _adventure = null;
                Emit("game_reset", new J());
            });
        }

        static void AdventureStartPostfix(object __instance)
        {
            Guard("adventure_start", delegate
            {
                _adventure = __instance as UnityEngine.Object;
                Emit("adventure_start", new J()
                    .S("adventure", Name(__instance))
                    .Raw("model", Shallow(Field(__instance, "Model")))
                    .O("threat_max", Field(__instance, "ThreatMax")));
                object model = Field(__instance, "Model");
                if (Str(Field(model, "Type")) == "Battleboard") EmitBattleboard(model);
            });
        }

        // Battle adventures have no Tiles: two 10x10 boards (BBBoard) whose skin comes from the model's BoardSettings.
        static void EmitBattleboard(object model)
        {
            StringBuilder skins = new StringBuilder("[");
            IEnumerable settings = Field(model, "BoardSettings") as IEnumerable;
            if (settings != null)
                foreach (object s in settings)
                {
                    if (skins.Length > 1) skins.Append(',');
                    skins.Append(ValueJson(Str(Field(s, "Skin"))));
                }
            StringBuilder boards = new StringBuilder("[");
            Type boardType = AccessTools.TypeByName("FFG.JIME.Battleboard.BBBoard");
            if (boardType != null)
                foreach (UnityEngine.Object o in Resources.FindObjectsOfTypeAll(boardType))
                {
                    Component c = o as Component;
                    if (c == null || !c.gameObject.scene.IsValid()) continue;
                    if (boards.Length > 1) boards.Append(',');
                    boards.Append(new J().S("name", c.gameObject.name).S("scene", c.gameObject.scene.name)
                        .Raw("pos", Vec(c.transform.position))
                        .B("active", c.gameObject.activeInHierarchy).ToString());
                }
            object visuals = null;
            Type visualsType = AccessTools.TypeByName("FFG.JIME.Battleboard.BBVisuals");
            if (visualsType != null) visuals = UnityEngine.Object.FindObjectOfType(visualsType);
            Emit("battleboard", new J()
                .Raw("skins", skins.Append(']').ToString())
                .Raw("boards", boards.Append(']').ToString())
                .Raw("visibility", ValueJson(Field(visuals, "boardsVisibility"))));
        }

        static void BoardVisibilityPostfix(object[] __args)
        {
            Guard("board_visibility", delegate
            {
                Emit("board_visibility", new J()
                    .Raw("board", ValueJson(__args != null && __args.Length > 0 ? __args[0] : null))
                    .Raw("visible", ValueJson(__args != null && __args.Length > 1 ? __args[1] : null)));
            });
        }

        static void HeroPostfix(object __instance, MethodBase __originalMethod, object[] __args)
        {
            Guard("hero", delegate
            {
                Emit("hero", new J()
                    .S("field", __originalMethod.Name.Replace("set_", ""))
                    .Raw("value", ValueJson(__args != null && __args.Length > 0 ? __args[0] : null))
                    .Raw("hero", Shallow(__instance)));
            });
        }

        // ---------------- texts ----------------

        static void LabelPostfix(object __instance, string value)
        {
            if (string.IsNullOrEmpty(value)) return;
            Guard("label", delegate
            {
                Component c = (Component)__instance;
                int id = c.GetInstanceID();
                string last;
                if (_lastLabelText.TryGetValue(id, out last) && last == value) return;
                _lastLabelText[id] = value;
                if (!c.gameObject.activeInHierarchy && value.Length < 3) return;

                string path = HierarchyPath(c.transform);
                string kind = "ui_text";
                if (path.Contains("MessagePopup")) kind = "message";
                else if (c.gameObject.name == "Label_Objective") kind = "objective";
                else if (path.Contains("Panel_GainAnimation") || path.Contains("Sprite_LoreGain")) kind = "gain";

                Emit(kind, new J()
                    .S("label", c.gameObject.name)
                    .S("path", path)
                    .S("text", value));

                if (kind == "message" && c.gameObject.name == "Label_Message" && c.transform.parent != null
                    && c.transform.parent.name == "MessagePopup")
                {
                    _pendingLabel = null;
                    if (PlainTilePlacement.IsMatch(value.Trim()) && File.Exists(_autoContinuePath))
                    {
                        _pendingLabel = c;
                        _pendingText = value;
                        _pendingAt = Time.unscaledTime + AutoContinueDelay;
                    }
                }
            });
        }

        // Presses the popup's Continue button the way an NGUI click does; gives up if the popup changed meanwhile.
        static void TickAutoContinue()
        {
            if (_pendingLabel == null || Time.unscaledTime < _pendingAt) return;
            Component label = _pendingLabel;
            string shown = Prop(label, "text") as string;
            if (shown != _pendingText || !label.gameObject.activeInHierarchy)
            {
                _pendingLabel = null;
                Emit("auto_continue", new J().S("text", _pendingText).B("clicked", false).S("reason", "popup changed"));
                return;
            }
            Transform button = label.transform.parent.Find("Buttons/Button_Continue");
            if (button == null || !button.gameObject.activeInHierarchy)
            {
                if (Time.unscaledTime > _pendingAt + AutoContinueTimeout)
                {
                    _pendingLabel = null;
                    Emit("auto_continue", new J().S("text", _pendingText).B("clicked", false).S("reason", "no continue button"));
                }
                return;
            }
            _pendingLabel = null;
            button.gameObject.SendMessage("OnClick", SendMessageOptions.DontRequireReceiver);
            Emit("auto_continue", new J().S("text", _pendingText).B("clicked", true));
        }

        // ---------------- scenario script ----------------

        static void ScriptPostfix(object __instance)
        {
            Guard("script", delegate
            {
                Emit("script", new J()
                    .S("action", __instance.GetType().Name)
                    .Raw("data", Shallow(__instance)));
            });
        }

        static void AnswerPostfix(object __instance, MethodBase __originalMethod, object[] __args)
        {
            Guard("answer", delegate
            {
                J args = new J();
                ParameterInfo[] ps = __originalMethod.GetParameters();
                for (int i = 0; __args != null && i < __args.Length; i++)
                    args.Raw(i < ps.Length ? ps[i].Name : "arg" + i, ValueJson(__args[i]));
                Emit("answer", new J()
                    .S("action", __instance.GetType().Name)
                    .S("method", __originalMethod.Name)
                    .Raw("args", args.ToString())
                    .O("selected", Field(__instance, "_selectedChoice")));
            });
        }

        // ---------------- reflection helpers ----------------

        static readonly Dictionary<string, FieldInfo> _fieldCache = new Dictionary<string, FieldInfo>();
        static readonly Dictionary<string, PropertyInfo> _propCache = new Dictionary<string, PropertyInfo>();

        static object Field(object o, string name)
        {
            if (o == null) return null;
            Type t = o.GetType();
            string key = t.FullName + "." + name;
            FieldInfo f;
            if (!_fieldCache.TryGetValue(key, out f))
            {
                for (Type x = t; x != null && f == null; x = x.BaseType) f = x.GetField(name, Declared);
                _fieldCache[key] = f;
            }
            return f == null ? null : f.GetValue(o);
        }

        static object Prop(object o, string name)
        {
            if (o == null) return null;
            Type t = o.GetType();
            string key = t.FullName + "." + name;
            PropertyInfo p;
            if (!_propCache.TryGetValue(key, out p))
            {
                for (Type x = t; x != null && p == null; x = x.BaseType) p = x.GetProperty(name, Declared);
                _propCache[key] = p;
            }
            try { return p == null ? null : p.GetValue(o, null); } catch { return null; }
        }

        static object Call(object o, string name, params object[] args)
        {
            foreach (MethodInfo m in o.GetType().GetMethods(All))
                if (m.Name == name && m.GetParameters().Length == args.Length)
                    return m.Invoke(o, args);
            return null;
        }

        static string Name(object o)
        {
            UnityEngine.Object uo = o as UnityEngine.Object;
            if (uo != null) return uo.name;
            return o == null ? null : o.ToString();
        }

        static string Str(object o)
        {
            if (o == null) return null;
            UnityEngine.Object uo = o as UnityEngine.Object;
            if (uo != null) return uo.name;
            if (o is UnityEngine.Object) return null;
            return o.ToString();
        }

        static string TileFromSpace(string spaceName)
        {
            if (spaceName == null) return null;
            int i = spaceName.IndexOf("_Space", StringComparison.Ordinal);
            return i > 0 ? spaceName.Substring(0, i) : null;
        }

        static string HierarchyPath(Transform t)
        {
            List<string> names = new List<string>();
            while (t != null && names.Count < 8) { names.Add(t.name); t = t.parent; }
            names.Reverse();
            return string.Join("/", names.ToArray());
        }

        static string Vec(Vector3 v)
        {
            return "[" + Num(v.x) + "," + Num(v.y) + "]";
        }

        static string ComponentList(object list)
        {
            IEnumerable e = list as IEnumerable;
            if (e == null) return "null";
            StringBuilder sb = new StringBuilder("[");
            bool first = true;
            foreach (object item in e)
            {
                Component c = item as Component;
                if (c == null) continue;
                if (!first) sb.Append(',');
                first = false;
                sb.Append(new J().S("name", c.gameObject.name).Raw("pos", Vec(c.transform.position)).ToString());
            }
            return sb.Append(']').ToString();
        }

        static string Shallow(object o)
        {
            if (o == null) return "null";
            J j = new J().S("_type", o.GetType().Name);
            UnityEngine.Object uo = o as UnityEngine.Object;
            if (uo != null) j.S("_name", uo.name);
            for (Type t = o.GetType(); t != null && t != typeof(MonoBehaviour) && t != typeof(ScriptableObject) && t != typeof(UnityEngine.Object) && t != typeof(object) && t.Name != "FsmStateAction"; t = t.BaseType)
            {
                foreach (FieldInfo f in t.GetFields(Declared))
                {
                    if (f.IsStatic || f.Name.StartsWith("<")) continue;
                    object v;
                    try { v = f.GetValue(o); } catch { continue; }
                    string vj = ValueJson(v);
                    if (vj != null) j.Raw(f.Name, vj);
                }
            }
            return j.ToString();
        }

        static string ValueJson(object v)
        {
            if (v == null) return "null";
            if (v is bool) return (bool)v ? "true" : "false";
            if (v is int || v is long || v is short || v is byte || v is uint) return Convert.ToString(v, CultureInfo.InvariantCulture);
            if (v is float) return Num((float)v);
            if (v is double) return Num((float)(double)v);
            string s = v as string;
            if (s != null) return J.Q(s.Length > 4000 ? s.Substring(0, 4000) : s);
            if (v is Enum) return J.Q(v.ToString());
            if (v is Vector3) return Vec((Vector3)v);
            UnityEngine.Object uo = v as UnityEngine.Object;
            if (uo != null) return J.Q(uo.name);
            if (v is UnityEngine.Object) return "null";

            Type t = v.GetType();
            if (t.Namespace == "HutongGames.PlayMaker")
            {
                object inner = Prop(v, "Value");
                if (inner != null && !(inner is UnityEngine.Object) && inner != v) return ValueJson(inner);
                return J.Q(v.ToString());
            }
            IEnumerable e = v as IEnumerable;
            if (e != null)
            {
                StringBuilder sb = new StringBuilder("[");
                int n = 0;
                foreach (object item in e)
                {
                    if (n >= 50) break;
                    string ij = item == null ? "null" : (item is IEnumerable && !(item is string) ? J.Q(item.GetType().Name) : ValueJson(item));
                    if (ij == null) ij = J.Q(item.GetType().Name);
                    if (n > 0) sb.Append(',');
                    sb.Append(ij);
                    n++;
                }
                return sb.Append(']').ToString();
            }
            string str;
            try { str = v.ToString(); } catch { return null; }
            return str == t.FullName ? null : J.Q(str);
        }

        static string Num(float f)
        {
            if (float.IsNaN(f) || float.IsInfinity(f)) return "null";
            return Math.Round(f, 4).ToString("R", CultureInfo.InvariantCulture);
        }

        // ---------------- output ----------------

        delegate void Action0();

        static void Guard(string where, Action0 a)
        {
            try { a(); }
            catch (Exception e) { EmitError(where + ": " + e.GetType().Name + ": " + e.Message); }
        }

        static void EmitError(string msg)
        {
            Emit("bridge_error", new J().S("error", msg));
        }

        static void Emit(string type, J body)
        {
            lock (_lock)
            {
                if (_out == null) return;
                _seq++;
                StringBuilder sb = new StringBuilder(256);
                sb.Append("{\"seq\":").Append(_seq);
                sb.Append(",\"ts\":").Append(J.Q(DateTime.Now.ToString("yyyy-MM-ddTHH:mm:ss.fff", CultureInfo.InvariantCulture)));
                sb.Append(",\"frame\":").Append(Time.frameCount);
                sb.Append(",\"type\":").Append(J.Q(type));
                string inner = body.Inner();
                if (inner.Length > 0) sb.Append(',').Append(inner);
                sb.Append('}');
                _out.WriteLine(sb.ToString());
            }
        }
    }

    class J
    {
        readonly StringBuilder _sb = new StringBuilder();

        J Key(string k)
        {
            if (_sb.Length > 0) _sb.Append(',');
            _sb.Append(Q(k)).Append(':');
            return this;
        }

        public J S(string k, string v) { Key(k).Append(v == null ? "null" : Q(v)); return this; }
        public J I(string k, long v) { Key(k).Append(v.ToString(CultureInfo.InvariantCulture)); return this; }
        public J F(string k, float v) { Key(k).Append(Math.Round(v, 3).ToString("R", CultureInfo.InvariantCulture)); return this; }
        public J B(string k, bool v) { Key(k).Append(v ? "true" : "false"); return this; }
        public J Raw(string k, string json) { Key(k).Append(json ?? "null"); return this; }

        public J O(string k, object v)
        {
            if (v == null) return Raw(k, "null");
            if (v is bool) return B(k, (bool)v);
            if (v is int || v is long || v is short) return I(k, Convert.ToInt64(v));
            if (v is float) return F(k, (float)v);
            return S(k, v.ToString());
        }

        J Append(string s) { _sb.Append(s); return this; }

        public string Inner() { return _sb.ToString(); }
        public override string ToString() { return "{" + _sb + "}"; }

        public static string Q(string s)
        {
            StringBuilder sb = new StringBuilder(s.Length + 2);
            sb.Append('"');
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
