"""
build_rulechain.py - sinh rulechain_si.json (dinh dang import Rule chain cua ThingsBoard/CoreIOT) tu cac
script TBEL trong coreiot/scripts. Sua script o do, chay lai file nay roi import lai. T12, T13

  python coreiot/build_rulechain.py

  Loai ban tin --Post telemetry--> Luu telemetry --> Theo profile
     SI_Sensor  --> Lay soil_min (server attr) --> Lay fan cua SI-Actuator --> Tuoi? --> lenh water --+
                |                                                        `-> Quat? --> setFan on/off -+--> Sang SI-Actuator --> RPC
                |--> Nhiet > 38? --> alarm HighTemperature (Major) / xoa
                `--> Bon can?   --> alarm TankEmpty (Major) / xoa
     SI_Actuator --> Tuoi loi?  --> alarm IrrigationFault (Critical) / xoa
  Loai ban tin --Post attributes--> Luu client attribute
  Loai ban tin --RPC Request to Device--> RPC   (lenh tu dashboard)
Notification (T13): Notification center > Rules, trigger Alarm cho 3 loai alarm tren (xem README).
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
P = "org.thingsboard.rule.engine."
nodes, conns = [], []


def tbel(name):
    with open(os.path.join(HERE, "scripts", name), encoding="utf-8") as f:
        return f.read()


def node(cls, name, cfg, x, y):
    nodes.append({"additionalInfo": {"description": "", "layoutX": x, "layoutY": y}, "type": P + cls, "name": name,
                  "debugMode": False, "singletonMode": False, "configurationVersion": 0, "configuration": cfg})
    return len(nodes) - 1


def link(a, b, rel):
    conns.append({"fromIndex": a, "toIndex": b, "type": rel})


def script(f, js):
    return {"scriptLang": "TBEL", "tbelScript": tbel(f), "jsScript": js}


TJS = "return {msg: msg, metadata: metadata, msgType: msgType};"


def create_alarm(t, sev, f):
    return {"scriptLang": "TBEL", "alarmDetailsBuildTbel": tbel(f), "alarmDetailsBuildJs": "return {};",
            "useMessageAlarmData": False, "overwriteAlarmDetails": True, "dynamicSeverity": False, "alarmType": t,
            "severity": sev, "propagate": True, "propagateToOwner": False,
            "propagateToTenant": False, "relationTypes": []}


def clear_alarm(t):
    return {"scriptLang": "TBEL", "alarmDetailsBuildTbel": tbel("details_clear.tbel"),
            "alarmDetailsBuildJs": "return {};", "alarmType": t}


n_type = node("filter.TbMsgTypeSwitchNode", "Loai ban tin", {"version": 0}, 40, 150)
n_ts = node("telemetry.TbMsgTimeseriesNode", "Luu telemetry",
            {"defaultTTL": 0, "useServerTs": False, "skipLatestPersistence": False}, 300, 150)
n_attr = node("telemetry.TbMsgAttributesNode", "Luu client attribute",
              {"scope": "CLIENT_SCOPE", "notifyDevice": False, "sendAttributesUpdatedNotification": False,
               "updateAttributesOnlyOnValueChange": True}, 300, 600)
n_sw = node("filter.TbDeviceTypeSwitchNode", "Theo profile", {"version": 0}, 560, 150)
# --- SI_Sensor: tuoi + quat
n_smin = node("metadata.TbGetAttributesNode", "Lay soil_min (server attr)",
              {"clientAttributeNames": [], "sharedAttributeNames": [], "serverAttributeNames": ["soil_min"],
               "latestTsKeyNames": [], "tellFailureIfAbsent": False, "getLatestValueWithTs": False}, 820, 40)
n_rel = node("metadata.TbGetRelatedAttributeNode", "Lay fan cua SI-Actuator",
             {"attrMapping": {"fan": "act_fan"}, "telemetry": True,
              "relationsQuery": {"direction": "FROM", "maxLevel": 1, "fetchLastLevelOnly": False,
                                 "filters": [{"relationType": "Controls", "entityTypes": ["DEVICE"]}]}}, 1080, 40)
n_wf = node("filter.TbJsFilterNode", "Tuoi? (soil < soil_min, bon con nuoc)", script("water_check.tbel", "return false;"),
            1340, 0)
n_wm = node("transform.TbTransformMsgNode", "Lenh water (src=rule)", script("water_rpc.tbel", TJS), 1600, 0)
n_fs = node("filter.TbJsSwitchNode", "Quat can doi?", script("fan_switch.tbel", "return [];"), 1340, 110)
n_fon = node("transform.TbTransformMsgNode", "Lenh setFan true", script("fan_on.tbel", TJS), 1600, 90)
n_foff = node("transform.TbTransformMsgNode", "Lenh setFan false", script("fan_off.tbel", TJS), 1600, 170)
n_orig = node("transform.TbChangeOriginatorNode", "Sang SI-Actuator (relation Controls)",
              {"originatorSource": "RELATED", "entityType": None, "entityNamePattern": None,
               "relationsQuery": {"direction": "FROM", "maxLevel": 1, "fetchLastLevelOnly": False,
                                  "filters": [{"relationType": "Controls", "entityTypes": ["DEVICE"]}]}}, 1860, 60)
n_rpc = node("rpc.TbSendRPCRequestNode", "RPC xuong Gateway", {"timeoutInSeconds": 60}, 2120, 60)
# --- SI_Sensor: alarm nhiet, bon can
n_hs = node("filter.TbJsSwitchNode", "Nhiet > 38?", script("heat_switch.tbel", "return [];"), 820, 260)
n_hc = node("action.TbCreateAlarmNode", "Alarm HighTemperature (Major)",
            create_alarm("HighTemperature", "MAJOR", "details_heat.tbel"), 1080, 230)
n_hx = node("action.TbClearAlarmNode", "Xoa HighTemperature", clear_alarm("HighTemperature"), 1080, 300)
n_ks = node("filter.TbJsSwitchNode", "Bon can?", script("tank_switch.tbel", "return [];"), 820, 380)
n_kc = node("action.TbCreateAlarmNode", "Alarm TankEmpty (Major)", create_alarm("TankEmpty", "MAJOR", "details_tank.tbel"),
            1080, 360)
n_kx = node("action.TbClearAlarmNode", "Xoa TankEmpty", clear_alarm("TankEmpty"), 1080, 430)
# --- SI_Actuator: tuoi loi
n_is = node("filter.TbJsSwitchNode", "Tuoi loi?", script("irr_switch.tbel", "return [];"), 820, 500)
n_ic = node("action.TbCreateAlarmNode", "Alarm IrrigationFault (Critical)",
            create_alarm("IrrigationFault", "CRITICAL", "details_irr.tbel"), 1080, 480)
n_ix = node("action.TbClearAlarmNode", "Xoa IrrigationFault", clear_alarm("IrrigationFault"), 1080, 550)

link(n_type, n_ts, "Post telemetry")
link(n_type, n_attr, "Post attributes")
link(n_type, n_rpc, "RPC Request to Device")   # nut/switch tren dashboard: thieu dong nay thi RPC khong xuong Gateway
link(n_ts, n_sw, "Success")
link(n_sw, n_smin, "SI_Sensor")
link(n_sw, n_hs, "SI_Sensor")
link(n_sw, n_ks, "SI_Sensor")
link(n_sw, n_is, "SI_Actuator")
link(n_smin, n_rel, "Success")
for r in ("Success", "Failure"):      # chua co relation / telemetry fan -> van chay tiep
    link(n_rel, n_wf, r)
    link(n_rel, n_fs, r)
link(n_wf, n_wm, "True")
link(n_wm, n_orig, "Success")
link(n_fs, n_fon, "On")
link(n_fs, n_foff, "Off")
link(n_fon, n_orig, "Success")
link(n_foff, n_orig, "Success")
link(n_orig, n_rpc, "Success")
link(n_hs, n_hc, "High")
link(n_hs, n_hx, "Normal")
link(n_ks, n_kc, "Empty")
link(n_ks, n_kx, "Ok")
link(n_is, n_ic, "Fault")
link(n_is, n_ix, "Ok")

chain = {"ruleChain": {"additionalInfo": {"description": "Tuoi cay tu chan doan: tuoi tu dong, quat, alarm"},
                       "name": "SI Smart Irrigation", "type": "CORE", "firstRuleNodeId": None, "root": False,
                       "debugMode": False, "configuration": None},
         "metadata": {"firstNodeIndex": n_type, "nodes": nodes, "connections": conns, "ruleChainConnections": None}}
out = os.path.join(HERE, "rulechain_si.json")
with open(out, "w", encoding="utf-8") as f:
    json.dump(chain, f, ensure_ascii=False, indent=2)
print(f"Da ghi {out}: {len(nodes)} node, {len(conns)} ket noi")
