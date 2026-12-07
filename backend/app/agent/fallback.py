# ruff: noqa: E501  (translation tables read better unwrapped)
"""Offline mode: a rule-based intent parser and templated answers, using the same tools.

Used when there's no API key, every model failed, or the quota is spent. It understands the core
questions in English, Spanish and Hindi; numbers still come only from the tools.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.money import lakh, rupees

Lang = str  # "en" | "es" | "hi"

RO_RE = re.compile(r"(?:\bRO\s*#?\s*)?\b([A-Z]-?\d{4}|\d{4})\b", re.IGNORECASE)
ES_HINT = re.compile(
    r"[¿¡áéíóúñ]|\b(qué|que|cómo|como|por qué|está|están|trabajos|pieza|piezas|dónde|hoy|"
    r"abre|muestra|riesgo|resumen|cuánto|aprob|pendiente|mensaje|avisa|planif)\w*",
    re.IGNORECASE,
)


def detect_lang(text: str) -> Lang:
    if re.search(r"[ऀ-ॿ]", text):
        return "hi"
    return "es" if ES_HINT.search(text) else "en"


@dataclass
class Intent:
    tool: str | None
    args: dict[str, Any]


VIEWS = [
    ("audit", r"audit|auditor|ऑडिट"),
    ("policies", r"polic|autonom|नीति|पॉलिसी"),
    ("impact", r"impact|impacto|इम्पैक्ट"),
    ("parts_desk", r"parts desk|mostrador|पार्ट्स डेस्क"),
    ("inbox", r"inbox|bandeja|इनबॉक्स"),
    ("control_tower", r"control tower|torre|कंट्रोल टावर|board|tablero"),
]


def _has(text: str, pattern: str) -> bool:
    return re.search(pattern, text, re.IGNORECASE) is not None


WALK_IN = (
    r"walk-?in|fit (it|them|her|him) in|squeeze|book (a|an|her|him|them)\b|"
    r"sin cita|agendar|agenda (un|una)|वॉक-इन|बुक कर"
)
MODELS = r"camry|corolla|rav ?4|highlander|tacoma|prius|sienna|bz4x"


def _visit(t: str) -> Intent:
    model = re.search(MODELS, t, re.IGNORECASE)
    year = re.search(r"\b(20[12]\d)\b", t)
    args: dict[str, Any] = {
        "model": (model.group(0) + (" hybrid" if _has(t, r"hybrid|híbrido") else "")) if model else "",
        "year": int(year.group(1)) if year else 2020,
        "concern": t,
        "waiter": not _has(t, r"drop.?off|leav(e|ing) it|deja|छोड़"),
    }
    return Intent("quote_visit", args)


PART_NO = re.compile(r"\b[0-9A-Z]{5}-[0-9A-Z]{5}\b", re.IGNORECASE)
STOCK = re.compile(r"\b([UN])-?\s?(\d{4})\b", re.IGNORECASE)
SPOT = re.compile(r"\b([AB])\s?(\d)\s?-\s?(\d{1,2})\b", re.IGNORECASE)
LOT_WORK = (
    r"wiper|cabin|filter|battery|brake|pads?\b|tire|tpms|oil|detail|recon|clean|dent|ding|scratch|chip|"
    r"needs|moved|move|parked|spot|limpia|parabrisas|batería|frenos|abolladura|movido|वाइपर|बैटरी|ब्रेक|"
    r"फ़िल्टर|फिल्टर|डेंट"
)
WHERE = r"\bwhere\b|find|locate|dónde|encuentra|ubica|कहाँ|कहां|ढूंढो|ढूँढो"
HOLD = r"\bhold\b|\bsold\b|en espera|vendido|होल्ड|बिक"
UNHOLD = r"(lift|remove|release|take off|clear)\w* (the |its )?hold|off hold|quita\w* la espera|होल्ड हटा"
LOT_SUMMARY = (
    r"\blot\b|(not|n't) (been )?seen|missing cars|recon queue|front line|inventario|lote|no (se han )?visto|"
    r"लॉट|नहीं देखी"
)


def _lot(t: str) -> Intent | None:
    stock = STOCK.search(t)
    if stock:
        stock_no = f"{stock.group(1).upper()}{stock.group(2)}"
        if _has(t, WHERE) and not _has(t, LOT_WORK):
            return Intent("find_vehicle", {"query": stock_no})
        args: dict[str, Any] = {"stock_no": stock_no, "findings": t}
        if spot := SPOT.search(t):
            args |= {"zone": spot.group(1).upper(), "row": int(spot.group(2)), "spot": int(spot.group(3))}
        if _has(t, UNHOLD):
            args["hold"] = False
        elif _has(t, HOLD):
            args["hold"] = True
        return Intent("log_lot_update", args)
    if _has(t, WHERE) and _has(t, MODELS):
        return Intent("find_vehicle", {"query": t})
    if _has(t, LOT_SUMMARY):
        return Intent("lot_summary", {})
    return None


YES = re.compile(
    r"^\s*(yes|yeah|yep|sure|ok(ay)?|please( do)?|go ahead|do it|s[ií]|claro|vale|हाँ|हां|जी)\b", re.IGNORECASE
)


def parse(text: str, last_reply: str = "") -> Intent:
    t = text.strip()
    # "Yes" to the question in the last answer ("Want me to find sources for RO 4459?").
    if YES.match(t) and len(t) < 30 and (asked := RO_RE.search(last_reply or "")) and "?" in last_reply:
        return Intent("find_sources", {"ro_number": asked.group(1).upper()})
    if (lot := _lot(t)) is not None:
        return lot
    if (part := PART_NO.search(t)) and not RO_RE.search(t.replace(part.group(0), "")):
        return Intent("network_stock", {"part_no": part.group(0).upper()})
    if _has(t, WALK_IN) or (
        _has(t, MODELS) and re.search(r"\b20[12]\d\b", t) and not re.search(r"\bRO\b", t)
    ):
        return _visit(t)
    ro = next(
        (m.group(1).upper() for m in RO_RE.finditer(t) if not re.match(r"\d{1,2}:\d{2}", m.group(0))), None
    )
    if _has(
        t, r"\b(open|go to|show me|take me|bring up)\b|abre|abrir|ir a|muéstrame|muestra|खोलो|दिखाओ|ले चलो"
    ):
        if ro:
            return Intent("navigate", {"view": "repair_order", "ro_number": ro})
        for view, pat in VIEWS:
            if _has(t, pat):
                return Intent("navigate", {"view": view})
    if _has(
        t, r"brief|morning|summary|wrap.?up|end of (the )?day|resumen|informe|buenos días|सारांश|ब्रीफ|सुबह"
    ):
        eod = _has(t, r"end of|wrap|today went|fin del día|cierre|दिन का|आज कैसा")
        return Intent("get_briefing", {"kind": "end_of_day" if eod else "morning"})
    if _has(
        t, r"impact|worth|roi|saving|how much money|value of|impacto|ahorr|cuánto vale|फ़ायदा|फायदा|इम्पैक्ट"
    ):
        return Intent("get_impact", {})
    if _has(t, r"re-?plan|reschedul|optimi[sz]|fill (the )?gaps?|replanific|reorganiz|reprogram|प्लान|शेड्यूल"):
        return Intent("propose_plan", {})
    if _has(t, r"approv|pending|inbox|waiting (on|for) me|aprob|pendiente|मंज़ूरी|मंजूरी|बाकी"):
        return Intent("list_pending_actions", {})
    if _has(t, r"polic|autonom|auto mode|guardrail|política|autonomía|नीति"):
        return Intent("get_policy", {})
    if ro:
        if _has(
            t, r"found|leak|broken|worn|crack|seep|needs? (a |new )|encontr|fuga|roto|gastad|लीक|खराब|टूट|मिला"
        ):
            return Intent("report_issue", {"ro_number": ro, "description": t})
        if _has(
            t,
            r"\btext|message|tell the customer|let the customer|customer know|notify|\bsms\b|mensaje|avisa|"
            r"escribe|संदेश|मैसेज|ग्राहक को",
        ):
            intent = (
                "ready"
                if _has(t, r"ready|listo|तैयार")
                else (
                    "back_on_track"
                    if _has(t, r"back on track|arrived|on time|llegó|a tiempo|आ गया")
                    else "delay"
                )
            )
            return Intent("draft_customer_message", {"ro_number": ro, "intent": intent})
        if _has(t, r"\border\b|\brequest\b|go ahead|get it|send it|pídel|pide|solicita|ordena|मंगाओ|ऑर्डर"):
            return Intent("propose_sourcing", {"ro_number": ro})
        if _has(
            t,
            r"source|where|find|option|alternativ|get the part|dónde|opci[oó]n|busca|consegui|कहाँ|कहां|विकल्प",
        ):
            return Intent("find_sources", {"ro_number": ro})
        return Intent("explain_ro", {"ro_number": ro})
    if _has(t, r"risk|short|missing|problem|stall|riesgo|falt|problema|जोखिम|कमी|ख़तर|खतर"):
        return Intent("list_at_risk_ros", {})
    if _has(t, r"idle|free|who('s| is)|gap|lift|ocios|libre|quién|hueco|खाली|कौन"):
        return Intent("get_service_board", {})
    if _has(
        t,
        r"how (are|is) (we|it|the day)|kpi|numbers|doing|promises|cómo vamos|números|promesas|हम कैसे|आंकड़े|कैसा चल",
    ):
        return Intent("get_kpis", {})
    return Intent(None, {})


T: dict[Lang, dict[str, str]] = {
    "en": {
        "help": "I can check what's at risk, explain an RO, compare sources, re-plan the day, draft a customer "
        "text, or give you the brief. Try “What's at risk today?”",
        "none_at_risk": "Nothing is at risk at {store} right now.",
        "at_risk": "{n} job{s} at risk at {store}:",
        "next_risk": "Want me to find sources for RO {ro}?",
        "ro": "RO {ro} ({vehicle}) is {status}{tech}. Promised {promised}.",
        "risk": "Risk: {headline}.",
        "sources": "Best option for the {part}: {source} ({method}), ready by {ready}, {cost} landed.",
        "alt": "Also: {source}, ready by {ready}.",
        "plan": "{headline} It's on screen to apply or discard.",
        "quote": "{vehicle}: {work} Soonest is {start} with {tech}, ready by {ready}. Shall I book it?",
        "quote_none": "{vehicle}: {work} There's no room left today.",
        "quote_car": "Which car is it? Say the year and model, like a 2019 Camry.",
        "lot_found": "{stock} is at {where}: {car}, {stage}, last seen {seen}.",
        "lot_more": "Also close: {others}.",
        "lot_none": "Nothing on the lot matches that. Try the stock number.",
        "lot_ready": "{what}. Say confirm to log it, or tap it on screen.",
        "net": "{part} ({part_no}): {where}.",
        "net_row": "{store} {on_hand} on hand ({share} to share)",
        "net_here": "{store} (here) {on_hand} on hand",
        "net_jobs": "Waiting on it here: RO {ros}. Open the RO to transfer or order it.",
        "net_none": "No job here is waiting on it; transfers and orders start from the repair order that needs the part.",
        "lot_summary": "{total} cars: {front} for sale, {recon} in recon (about {cost} a day waiting). Not seen in a week: {missing}.",
        "prepared": "Prepared: {action}. Confirm it on screen.",
        "blocked": "That's blocked by your policy: {reason}",
        "drafted": "I drafted the text in {lang}. Review and send it on screen.",
        "issue": "Add {work} to RO {ro}? Confirm on screen.",
        "kpis": "So far at {store}: {done} jobs done, {kept} promises kept, {hours} flagged hours, {stalls} stalls.",
        "impact": "Across {days} simulated days, PartsPilot adds about {day} labour gross profit a day "
        "(about {year} a year per store). Promises kept go from {pk0}% to {pk1}%.",
        "pending_none": "Nothing is waiting for your approval.",
        "pending": "{n} waiting for your approval:",
        "policy": "{store} runs in {tier} mode.",
        "board": "Idle windows coming up:",
        "board_none": "No technician has a gap of 30 minutes or more ahead.",
        "navigate": "Opening {label}.",
        "error": "I couldn't do that: {error}.",
    },
    "es": {
        "help": "Puedo revisar qué está en riesgo, explicar una orden, comparar fuentes, replanificar el día, "
        "redactar un mensaje al cliente o darte el resumen. Prueba «¿Qué está en riesgo hoy?»",
        "none_at_risk": "Ahora mismo no hay nada en riesgo en {store}.",
        "at_risk": "{n} trabajo{s} en riesgo en {store}:",
        "next_risk": "¿Busco fuentes para la RO {ro}?",
        "ro": "La RO {ro} ({vehicle}) está {status}{tech}. Prometida para las {promised}.",
        "risk": "Riesgo: {headline}.",
        "sources": "Mejor opción para {part}: {source} ({method}), lista a las {ready}, {cost} puesta en tienda.",
        "alt": "También: {source}, lista a las {ready}.",
        "plan": "{headline} Está en pantalla para aplicarlo o descartarlo.",
        "quote": "{vehicle}: {work} Lo antes posible es a las {start} con {tech}, listo a las {ready}. ¿Lo agendo?",
        "quote_none": "{vehicle}: {work} Hoy ya no hay espacio.",
        "quote_car": "¿Qué auto es? Dime el año y el modelo, por ejemplo un Camry 2019.",
        "lot_found": "{stock} está en {where}: {car}, {stage}, visto {seen}.",
        "lot_more": "También: {others}.",
        "lot_none": "No hay nada en el lote que coincida. Prueba con el número de inventario.",
        "lot_ready": "{what}. Di confirmar para registrarlo, o tócalo en pantalla.",
        "net": "{part} ({part_no}): {where}.",
        "net_row": "{store} {on_hand} en existencia ({share} para compartir)",
        "net_here": "{store} (aquí) {on_hand} en existencia",
        "net_jobs": "Lo esperan aquí: RO {ros}. Abre la RO para pedir el traspaso o la orden.",
        "net_none": "Ningún trabajo aquí lo espera; los traspasos y pedidos se hacen desde la orden que necesita la pieza.",
        "lot_summary": "{total} autos: {front} a la venta, {recon} en reacondicionamiento (unos {cost} al día). Sin ver en una semana: {missing}.",
        "prepared": "Preparado: {action}. Confírmalo en pantalla.",
        "blocked": "Tu política lo bloquea: {reason}",
        "drafted": "Redacté el mensaje en {lang}. Revísalo y envíalo en pantalla.",
        "issue": "¿Agrego {work} a la RO {ro}? Confírmalo en pantalla.",
        "kpis": "Hasta ahora en {store}: {done} trabajos terminados, {kept} promesas cumplidas, {hours} horas "
        "facturadas, {stalls} paradas.",
        "impact": "En {days} días simulados, PartsPilot suma unos {day} de margen de mano de obra al día "
        "(unos {year} al año por tienda). Las promesas cumplidas pasan de {pk0}% a {pk1}%.",
        "pending_none": "No hay nada esperando tu aprobación.",
        "pending": "{n} esperando tu aprobación:",
        "policy": "{store} funciona en modo {tier}.",
        "board": "Huecos libres próximos:",
        "board_none": "Ningún técnico tiene un hueco de 30 minutos o más.",
        "navigate": "Abriendo {label}.",
        "error": "No pude hacerlo: {error}.",
    },
    "hi": {
        "help": "मैं बता सकता हूँ कि क्या जोखिम में है, किसी RO की स्थिति, पार्ट कहाँ से मिलेगा, दिन का नया प्लान, "
        "ग्राहक के लिए संदेश, या आज का सारांश। पूछिए: “आज क्या जोखिम में है?”",
        "none_at_risk": "{store} में अभी कुछ भी जोखिम में नहीं है।",
        "at_risk": "{store} में {n} काम जोखिम में हैं:",
        "next_risk": "क्या मैं RO {ro} के लिए पार्ट के स्रोत खोजूँ?",
        "ro": "RO {ro} ({vehicle}) की स्थिति: {status}{tech}। वादा: {promised}।",
        "risk": "जोखिम: {headline}।",
        "sources": "{part} के लिए सबसे अच्छा विकल्प: {source} ({method}), {ready} तक तैयार, {cost}।",
        "alt": "दूसरा विकल्प: {source}, {ready} तक।",
        "plan": "{headline} प्लान स्क्रीन पर है, लागू करें या हटाएँ।",
        "quote": "{vehicle}: {work} सबसे जल्दी {start} बजे {tech} के साथ, {ready} तक तैयार। बुक कर दूँ?",
        "quote_none": "{vehicle}: {work} आज जगह नहीं बची है।",
        "quote_car": "कौन सी गाड़ी है? साल और मॉडल बताइए, जैसे 2019 Camry।",
        "lot_found": "{stock} {where} पर है: {car}, {stage}, आख़िरी बार {seen} देखी गई।",
        "lot_more": "पास में: {others}।",
        "lot_none": "लॉट पर ऐसी कोई गाड़ी नहीं मिली। स्टॉक नंबर बताइए।",
        "lot_ready": "{what}। दर्ज करने के लिए कन्फ़र्म बोलिए, या स्क्रीन पर टैप कीजिए।",
        "net": "{part} ({part_no}): {where}।",
        "net_row": "{store} में {on_hand} ({share} दे सकते हैं)",
        "net_here": "{store} (यहाँ) में {on_hand}",
        "net_jobs": "यहाँ इसका इंतज़ार: RO {ros}। ट्रांसफ़र या ऑर्डर के लिए RO खोलें।",
        "net_none": "यहाँ कोई काम इसका इंतज़ार नहीं कर रहा; ट्रांसफ़र और ऑर्डर उसी RO से होते हैं जिसे पार्ट चाहिए।",
        "lot_summary": "{total} गाड़ियाँ: {front} बिक्री के लिए, {recon} रीकॉन में (रोज़ लगभग {cost})। एक हफ़्ते से नहीं देखी: {missing}।",
        "prepared": "तैयार है: {action}। स्क्रीन पर पुष्टि करें।",
        "blocked": "आपकी नीति इसे रोकती है: {reason}",
        "drafted": "संदेश {lang} में तैयार है। स्क्रीन पर देखकर भेजें।",
        "issue": "RO {ro} में {work} जोड़ें? स्क्रीन पर पुष्टि करें।",
        "kpis": "{store} में अब तक: {done} काम पूरे, {kept} वादे निभाए, {hours} फ्लैग्ड घंटे, {stalls} रुकावटें।",
        "impact": "{days} सिम्युलेटेड दिनों में PartsPilot हर दिन लगभग {day} लेबर ग्रॉस प्रॉफ़िट जोड़ता है "
        "(हर स्टोर के लिए साल में लगभग {year})। निभाए गए वादे {pk0}% से {pk1}% हो जाते हैं।",
        "pending_none": "आपकी मंज़ूरी के लिए कुछ बाकी नहीं है।",
        "pending": "{n} काम आपकी मंज़ूरी का इंतज़ार कर रहे हैं:",
        "policy": "{store} {tier} मोड में चल रहा है।",
        "board": "आगे के खाली समय:",
        "board_none": "किसी तकनीशियन के पास 30 मिनट या उससे ज़्यादा का खाली समय नहीं है।",
        "navigate": "{label} खोल रहा हूँ।",
        "error": "यह नहीं हो सका: {error}।",
    },
}
LANG_NAME = {
    "en": {"en": "English", "es": "Spanish", "hi": "Hindi"},
    "es": {"en": "inglés", "es": "español", "hi": "hindi"},
    "hi": {"en": "अंग्रेज़ी", "es": "स्पैनिश", "hi": "हिंदी"},
}


def render(lang: Lang, tool: str | None, data: dict[str, Any]) -> str:
    t = T.get(lang, T["en"])
    if tool is None:
        return t["help"]
    if tool == "list_at_risk_ros":
        rows = data.get("at_risk", [])
        if not rows:
            return t["none_at_risk"].format(store=data.get("store", ""))
        lines = [
            t["at_risk"].format(n=len(rows), s="s" if len(rows) != 1 else "", store=data.get("store", ""))
        ]
        lines += [f"- RO {r['ro']}: {r['headline']}" for r in rows[:4]]
        lines.append(t["next_risk"].format(ro=rows[0]["ro"]))
        return "\n".join(lines)
    if tool == "explain_ro":
        tech = f" ({data['technician']})" if data.get("technician") else ""
        out = t["ro"].format(
            ro=data["ro"],
            vehicle=data["vehicle"],
            status=data["status"],
            tech=tech,
            promised=data["promised"],
        )
        if data.get("risk"):
            out += " " + t["risk"].format(headline=data["risk"]["headline"])
        return out
    if tool == "find_sources":
        opts = [o for o in data.get("options", []) if o.get("allowed")]
        if not opts:
            return data.get("summary", "")
        best = next((o for o in opts if o.get("recommended")), opts[0])
        found = [
            t["sources"].format(
                part=data.get("part", "").lower(),
                source=best["source"],
                method=best["method"],
                ready=best["ready_by"],
                cost=rupees(best["landed_cost"]),
            )
        ]
        found += [t["alt"].format(source=o["source"], ready=o["ready_by"]) for o in opts if o is not best][:2]
        return "\n".join(found)
    if tool == "propose_plan":
        return t["plan"].format(headline=data.get("headline", ""))
    if tool == "find_vehicle":
        cars = data.get("found") or []
        if not cars:
            return t["lot_none"]
        c = cars[0]
        out = t["lot_found"].format(
            stock=c["stock_no"], car=c["car"], where=c["where"], stage=c["stage"], seen=c["seen"]
        )
        if len(cars) > 1:
            out += " " + t["lot_more"].format(
                others=", ".join(f"{x['stock_no']} ({x['where']})" for x in cars[1:4])
            )
        return out
    if tool == "log_lot_update":
        return t["lot_ready"].format(what=data.get("readback", ""))
    if tool == "network_stock":
        rows = data.get("stores") or []
        where = ", ".join(
            t["net_row" if r["km"] else "net_here"].format(
                store=r["store"], on_hand=r["on_hand"], share=r["can_share"]
            )
            for r in rows[:4]
        )
        waiting = data.get("jobs_waiting_here") or []
        tail = t["net_jobs"].format(ros=", ".join(waiting)) if waiting else t["net_none"]
        return (
            t["net"].format(part=data.get("part", ""), part_no=data.get("part_no", ""), where=where)
            + " "
            + tail
        )
    if tool == "lot_summary":
        stages = data.get("by_stage", {})
        missing = ", ".join(c["stock_no"] for c in data.get("not_seen_7_days", [])) or "-"
        recon = sum(stages.get(k, 0) for k in ("needs_recon", "recon_queued", "in_recon", "waiting_parts"))
        return t["lot_summary"].format(
            total=data.get("cars", 0),
            front=stages.get("front_line", 0),
            recon=recon,
            missing=missing,
            cost=rupees(data.get("recon_queue_cost_per_day", 0)),
        )
    if tool == "quote_visit":
        options = data.get("options") or []
        if not options:
            return t["quote_none"].format(vehicle=data.get("vehicle", ""), work=data.get("work", ""))
        o = options[0]
        return t["quote"].format(
            vehicle=data.get("vehicle", ""),
            work=data.get("work", ""),
            start=o["start"],
            tech=str(o["tech"]).split()[0],
            ready=o["ready_by"],
        )
    if tool == "propose_sourcing":
        if data.get("status") == "blocked by policy":
            return t["blocked"].format(reason=data.get("reason", ""))
        return t["prepared"].format(action=data.get("action", ""))
    if tool == "draft_customer_message":
        return t["drafted"].format(lang=LANG_NAME[lang].get(data.get("language", "en"), "English"))
    if tool == "report_issue":
        return t["issue"].format(
            work=data.get("work", "").lower(), ro=data.get("ro", data.get("ro_number", ""))
        )
    if tool == "get_kpis":
        s = data.get("so_far", {})
        return t["kpis"].format(
            store=data.get("store", ""),
            done=s.get("jobs_done", 0),
            kept=s.get("promises_kept", ""),
            hours=s.get("flagged_hours", 0),
            stalls=s.get("stalls", 0),
        )
    if tool == "get_impact":
        pk = data.get("promises_kept", {})
        return t["impact"].format(
            days=data.get("days_simulated", 0),
            day=rupees(data.get("extra_labor_gross_profit_per_day", 0)),
            year=lakh(data.get("per_store_per_year") or 0),
            pk0=pk.get("today_way", 0),
            pk1=pk.get("with_partspilot", 0),
        )
    if tool == "get_briefing":
        return "\n".join([data.get("headline", ""), *[f"- {i}" for i in data.get("items", [])]])
    if tool == "list_pending_actions":
        rows = data.get("waiting", [])
        if not rows:
            return t["pending_none"]
        return "\n".join([t["pending"].format(n=len(rows)), *[f"- {r['what']}" for r in rows[:5]]])
    if tool == "get_policy":
        return t["policy"].format(store=data.get("store", ""), tier=data.get("autonomy", ""))
    if tool == "get_service_board":
        rows = [
            f"- {x['tech']}: {', '.join(x['idle_windows'])}"
            for x in data.get("technicians", [])
            if x["idle_windows"]
        ]
        return "\n".join([t["board"], *rows[:6]]) if rows else t["board_none"]
    if tool == "navigate":
        return t["navigate"].format(label=data.get("status", "").removeprefix("opened ").strip() or "it")
    return t["help"]


def ask_for_car(lang: Lang) -> str:
    return T.get(lang, T["en"])["quote_car"]


def render_error(lang: Lang, error: str) -> str:
    return T.get(lang, T["en"])["error"].format(error=error)
