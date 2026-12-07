"""Customer messages in the customer's language (English, Spanish, Hindi).

Messages are assembled from templates on the server: names come from the customer record and
phone numbers never leave the server. The agent (M6) may suggest wording, but what is sent is
always a reviewed template like these.
"""

from __future__ import annotations

from app.domain.governance import CustomerMessage, MessageIntent
from app.domain.models import Minute, RepairOrder
from app.money import rupees
from app.sim.world import World

PART_NAMES = {
    "en": {
        "front_pads": "new front brake pads",
        "water_pump": "a new water pump",
        "inverter_pump": "a new inverter coolant pump",
        "cabin_filter": "a new cabin air filter",
        "front_rotor": "new front brake rotors",
        "alternator": "a new alternator",
    },
    "es": {
        "front_pads": "las pastillas de freno delanteras",
        "water_pump": "la bomba de agua",
        "inverter_pump": "la bomba de refrigerante del inversor",
        "cabin_filter": "el filtro de cabina",
        "front_rotor": "los discos de freno delanteros",
        "alternator": "el alternador",
    },
    "hi": {
        "front_pads": "फ्रंट ब्रेक पैड सेट",
        "water_pump": "वॉटर पंप",
        "inverter_pump": "इन्वर्टर कूलेंट पंप",
        "cabin_filter": "केबिन फ़िल्टर",
        "front_rotor": "फ्रंट ब्रेक रोटर",
        "alternator": "अल्टरनेटर",
    },
}

OPTIONS = {
    MessageIntent.DELAY: {
        "en": ["Keep waiting", "Loaner car", "Reschedule"],
        "es": ["Seguir esperando", "Vehículo de cortesía", "Reprogramar"],
        "hi": ["इंतज़ार करूँगा/करूँगी", "लोनर कार", "समय बदलें"],
    },
    MessageIntent.ADDITIONAL_WORK: {
        "en": ["Approve", "Decline"],
        "es": ["Aprobar", "Rechazar"],
        "hi": ["मंज़ूर", "मना"],
    },
}

TEMPLATES: dict[str, dict[MessageIntent, str]] = {
    "en": {
        MessageIntent.ADDITIONAL_WORK: (
            "Hi {name}, this is {store} Service. While working on your {vehicle} we found "
            "it needs: {work}. The repair is {price} (parts and labour) and your "
            "{vehicle} would be ready by {ready}. Reply 1 to approve or 2 to decline."
        ),
        MessageIntent.DELAY: (
            "Hi {name}, this is {store} Service. Your {vehicle} needs {part}, which arrives at "
            "{arrives}. We now expect it ready by {ready} instead of {promise}. Reply 1 to keep "
            "waiting, 2 for a loaner car, or 3 to reschedule."
        ),
        MessageIntent.SCHEDULE_CHANGE: (
            "Hi {name}, good news from {store} Service: we can start your {vehicle} at "
            "{start} instead of {old}. It should be ready by {ready}."
        ),
        MessageIntent.BACK_ON_TRACK: (
            "Hi {name}, an update from {store} Service: the part for your {vehicle} is "
            "here and we're back on schedule. Expected ready time: {ready}."
        ),
        MessageIntent.READY: "Hi {name}, your {vehicle} is ready for pickup at {store}.",
    },
    "es": {
        MessageIntent.ADDITIONAL_WORK: (
            "Hola {name}, le escribe el servicio de {store}. Al trabajar en su {vehicle} "
            "encontramos que necesita: {work}. La reparación cuesta {price} (piezas y "
            "mano de obra) y su {vehicle} estaría listo a las {ready}. Responda 1 para "
            "aprobar o 2 para rechazar."
        ),
        MessageIntent.DELAY: (
            "Hola {name}, le escribe el servicio de {store}. Su {vehicle} necesita {part}; la pieza "
            "llega a las {arrives}. Ahora calculamos que estará listo a las {ready} en lugar de las "
            "{promise}. Responda 1 para seguir esperando, 2 para un vehículo de cortesía o 3 para "
            "reprogramar."
        ),
        MessageIntent.SCHEDULE_CHANGE: (
            "Hola {name}, buenas noticias del servicio de {store}: podemos empezar con su "
            "{vehicle} a las {start} en lugar de las {old}. Debería estar listo a las "
            "{ready}."
        ),
        MessageIntent.BACK_ON_TRACK: (
            "Hola {name}, novedades del servicio de {store}: la pieza para su {vehicle} ya "
            "llegó y volvemos al horario previsto. Hora estimada de entrega: {ready}."
        ),
        MessageIntent.READY: "Hola {name}, su {vehicle} está listo para recoger en {store}.",
    },
    "hi": {
        MessageIntent.ADDITIONAL_WORK: (
            "नमस्ते {name}, {store} सर्विस से संदेश। आपकी {vehicle} पर काम करते समय पता चला "
            "कि इसमें यह काम चाहिए: {work}। मरम्मत का खर्च {price} (पार्ट्स और लेबर) है, "
            "और गाड़ी {ready} तक तैयार हो जाएगी। मंज़ूरी के लिए 1, या मना करने के लिए 2 "
            "भेजें।"
        ),
        MessageIntent.DELAY: (
            "नमस्ते {name}, {store} सर्विस से संदेश। आपकी {vehicle} के लिए {part} चाहिए, जो {arrives} "
            "तक पहुँचेगा। अब हमें उम्मीद है कि गाड़ी {promise} की जगह {ready} तक तैयार होगी। "
            "इंतज़ार करने के लिए 1, लोनर कार के लिए 2, या समय बदलने के लिए 3 भेजें।"
        ),
        MessageIntent.SCHEDULE_CHANGE: (
            "नमस्ते {name}, {store} सर्विस से अच्छी खबर: हम आपकी {vehicle} का काम {old} की "
            "जगह {start} पर शुरू कर सकते हैं। गाड़ी {ready} तक तैयार होनी चाहिए।"
        ),
        MessageIntent.BACK_ON_TRACK: (
            "नमस्ते {name}, {store} सर्विस से अपडेट: आपकी {vehicle} का पार्ट आ गया है और काम "
            "समय पर है। तैयार होने का अनुमानित समय: {ready}।"
        ),
        MessageIntent.READY: "नमस्ते {name}, आपकी {vehicle} {store} पर लेने के लिए तैयार है।",
    },
}


def local_time(t: Minute, lang: str) -> str:
    """A time a customer reads; past midnight it says so ("1:00 PM tomorrow"), so a later day
    never reads as an earlier time today."""
    h24, m = divmod(t % 1440, 60)
    h12 = 12 if h24 % 12 == 0 else h24 % 12
    later = t >= 1440
    if lang == "es":
        return f"{h12}:{m:02d} {'a. m.' if h24 < 12 else 'p. m.'}" + (" de mañana" if later else "")
    if lang == "hi":
        period = "सुबह" if h24 < 12 else ("दोपहर" if h24 < 16 else "शाम")
        return ("कल " if later else "") + f"{period} {h12}:{m:02d}"
    return f"{h12}:{m:02d} {'AM' if h24 < 12 else 'PM'}" + (" tomorrow" if later else "")


# A delay that isn't about a part: the day's plan moved the job past its promise.
LATE: dict[str, str] = {
    "en": (
        "Hi {name}, this is {store} Service. Your {vehicle} is taking longer than we planned: we now "
        "expect it ready by {ready} instead of {promise}. Reply 1 to keep waiting, 2 for a loaner car, "
        "or 3 to reschedule."
    ),
    "es": (
        "Hola {name}, le escribe el servicio de {store}. Su {vehicle} está tardando más de lo previsto: "
        "ahora calculamos que estará listo a las {ready} en lugar de las {promise}. Responda 1 para "
        "seguir esperando, 2 para un vehículo de cortesía o 3 para reprogramar."
    ),
    "hi": (
        "नमस्ते {name}, {store} सर्विस से संदेश। आपकी {vehicle} में योजना से ज़्यादा समय लग रहा है: अब हमें "
        "उम्मीद है कि गाड़ी {promise} की जगह {ready} तक तैयार होगी। इंतज़ार करने के लिए 1, लोनर कार के लिए 2, "
        "या समय बदलने के लिए 3 भेजें।"
    ),
}


def draft(
    world: World,
    ro: RepairOrder,
    intent: MessageIntent,
    t: Minute,
    *,
    part_class: str | None = None,
    part_desc: str = "a part",
    arrives: Minute | None = None,
    ready: Minute | None = None,
    start: Minute | None = None,
    old: Minute | None = None,
    price: int = 0,
    line_desc: str = "",
) -> CustomerMessage:
    customer = world.customers[ro.customer_id]
    lang = customer.language if customer.language in TEMPLATES else "en"
    store = world.stores[ro.store_id]
    vehicle = ro.vehicle_label.rsplit(" ", 1)[0] if ro.vehicle_label.count(" ") >= 2 else ro.vehicle_label
    fallback = {
        "en": part_desc.lower() if part_desc.lower().startswith(("a ", "new ")) else f"a {part_desc.lower()}",
        "es": "una pieza",
        "hi": "एक पार्ट",
    }[lang]
    part = PART_NAMES[lang].get(part_class or "", fallback)
    work = {"en": line_desc.lower(), "es": f"cambiar {part}", "hi": f"{part} बदलना"}[lang]
    template = (
        LATE[lang]
        if intent == MessageIntent.DELAY and part_class is None and arrives is None
        else TEMPLATES[lang][intent]
    )
    body = template.format(
        work=work,
        price=rupees(price),
        name=customer.first_name,
        store=store.short_name,
        vehicle=vehicle,
        part=part,
        arrives=local_time(arrives or t, lang),
        ready=local_time(ready or ro.promise_time, lang),
        promise=local_time(ro.promise_time, lang),
        start=local_time(start or t, lang),
        old=local_time(old or t, lang),
    )
    body = body.replace("m.. ", "m. ").replace("m..", "m.")  # "p. m." at the end of a sentence
    return CustomerMessage(
        id=world.next_id("msg"),
        store_id=ro.store_id,
        ro_id=ro.id,
        ro_number=ro.number,
        customer_id=customer.id,
        first_name=customer.first_name,
        language=lang,
        intent=intent,
        body=body,
        options=OPTIONS.get(intent, {}).get(lang, []),
        created_at=t,
        ready_by=ready if intent in (MessageIntent.DELAY, MessageIntent.ADDITIONAL_WORK) else None,
    )


# The store's reply to a customer's choice, sent the moment they answer, so nobody is left
# wondering whether "3" was received. Reviewed templates, like every other text.
CONFIRM: dict[str, dict[str, str]] = {
    "en": {
        "wait": "Thanks {name}. We'll have your {vehicle} ready by {ready} and text you the moment it is.",
        "loaner": "Thanks {name}. A loaner car is waiting for you at the {store} desk. We'll text you "
        "when your {vehicle} is ready.",
        "pickup": "Thanks {name}. Your {vehicle} will be ready for pickup at {ready}. No need to wait today.",
        "visit": "Thanks {name}. We've moved your {vehicle}'s visit to {ready}. See you then.",
        "approved": "Thanks {name}. We'll go ahead with the work and have your {vehicle} ready by {ready}.",
        "declined": "Thanks {name}. We won't do that work today. We'll text you when your {vehicle} is "
        "ready.",
    },
    "es": {
        "wait": "Gracias, {name}. Su {vehicle} estará listo a las {ready} y le avisaremos en cuanto lo esté.",
        "loaner": "Gracias, {name}. Le espera un vehículo de cortesía en el mostrador de {store}. Le "
        "avisaremos cuando su {vehicle} esté listo.",
        "pickup": "Gracias, {name}. Su {vehicle} estará listo para recoger a las {ready}. No hace falta "
        "esperar hoy.",
        "visit": "Gracias, {name}. Hemos cambiado la cita de su {vehicle} a las {ready}. Hasta entonces.",
        "approved": "Gracias, {name}. Haremos el trabajo y su {vehicle} estará listo a las {ready}.",
        "declined": "Gracias, {name}. No haremos ese trabajo hoy. Le avisaremos cuando su {vehicle} esté "
        "listo.",
    },
    "hi": {
        "wait": "धन्यवाद {name}। आपकी {vehicle} {ready} तक तैयार होगी, तैयार होते ही हम आपको संदेश भेजेंगे।",
        "loaner": "धन्यवाद {name}। {store} डेस्क पर आपके लिए लोनर कार तैयार है। आपकी {vehicle} तैयार होने पर हम "
        "संदेश भेजेंगे।",
        "pickup": "धन्यवाद {name}। आपकी {vehicle} {ready} पर लेने के लिए तैयार होगी। आज इंतज़ार करने की ज़रूरत नहीं।",
        "visit": "धन्यवाद {name}। आपकी {vehicle} की विज़िट अब {ready} पर है। तब मिलते हैं।",
        "approved": "धन्यवाद {name}। हम काम शुरू करेंगे, आपकी {vehicle} {ready} तक तैयार होगी।",
        "declined": "धन्यवाद {name}। आज वह काम नहीं होगा। आपकी {vehicle} तैयार होने पर हम संदेश भेजेंगे।",
    },
}


def confirmation(
    world: World, ro: RepairOrder, t: Minute, kind: str, ready: Minute | None
) -> CustomerMessage:
    """The store's automatic reply to a customer's choice, already delivered."""
    customer = world.customers[ro.customer_id]
    lang = customer.language if customer.language in CONFIRM else "en"
    store = world.stores[ro.store_id]
    vehicle = ro.vehicle_label.rsplit(" ", 1)[0] if ro.vehicle_label.count(" ") >= 2 else ro.vehicle_label
    body = CONFIRM[lang][kind].format(
        name=customer.first_name,
        store=store.short_name,
        vehicle=vehicle,
        ready=local_time(ready if ready is not None else ro.promise_time, lang),
    )
    return CustomerMessage(
        id=world.next_id("msg"),
        store_id=ro.store_id,
        ro_id=ro.id,
        ro_number=ro.number,
        customer_id=customer.id,
        first_name=customer.first_name,
        language=lang,
        intent=MessageIntent.CONFIRMATION,
        body=body.replace("m.. ", "m. ").replace("m..", "m."),
        status="delivered",
        created_at=t,
        sent_at=t,
        sent_by="PartsPilot auto-reply",
    )
