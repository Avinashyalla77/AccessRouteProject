// ============================================================
// AccessRoute VisionRoute — Blind Navigation Module (EN / HI / TE)
// Features:
//   - Spoken multi-language onboarding: English, Hindi, Telugu
//     (Volume Up/Down cycles language; 2s Power Hold confirms selection)
//   - Spoken instructions & warnings strictly conveyed in selected language
//   - 2s Power Hold toggles Live Camera ("Live camera enabled/stopped")
//   - 2s Volume Up/Down Holds start/stop navigation ("Started/Stopped navigation")
//   - Direct auto-reporting of detected obstacles to Admin SQLite DB
//   - Strict safety protocol (never issues raw CV left/right turn directives)
// ============================================================

(function () {
    'use strict';

    const Shared = window.AccessRouteShared;
    const $ = s => document.querySelector(s);
    const $$ = s => document.querySelectorAll(s);

    // ============================================================
    // 1. MULTI-LANGUAGE LOCALIZATION SYSTEM (English / Hindi / Telugu)
    // ============================================================

    const LANGUAGES = [
        { code: 'en', speechLang: 'en-IN', voicePrefix: 'en', label: 'English', shortLabel: 'EN' },
        { code: 'hi', speechLang: 'hi-IN', voicePrefix: 'hi', label: 'हिन्दी (Hindi)', shortLabel: 'HI' },
        { code: 'te', speechLang: 'te-IN', voicePrefix: 'te', label: 'తెలుగు (Telugu)', shortLabel: 'TE' },
    ];

    const NODE_NAMES_I18N = {
        en: {
            'main-gate': 'Main Gate', 'side-entrance': 'Side Entrance', 'gf-corridor-s': 'South Corridor',
            'gf-corridor-c': 'Central Lobby', 'gf-corridor-n': 'North Corridor', 'classroom-101': 'Classroom 101',
            'classroom-102': 'Classroom 102', 'library': 'Library', 'cafeteria': 'Cafeteria',
            'gf-lift': 'Lift Ground Floor', 'gf-stairs': 'Stairs Ground Floor', 'gf-ramp': 'Outdoor Ramp Ground Floor',
            'ff-lift': 'Lift First Floor', 'ff-stairs': 'Stairs First Floor', 'ff-ramp': 'Outdoor Ramp First Floor',
            'ff-corridor-n': 'North Corridor First Floor', 'ff-corridor-c': 'Central Corridor First Floor',
            'ff-corridor-s': 'South Corridor First Floor', 'lab-201': 'Computer Lab 201',
            'lab-202': 'Electronics Lab 202', 'seminar-hall': 'Seminar Hall', 'faculty-office': 'Faculty Office',
        },
        hi: {
            'main-gate': 'मुख्य द्वार (मेन गेट)', 'side-entrance': 'साइड प्रवेश द्वार', 'gf-corridor-s': 'दक्षिण गलियारा',
            'gf-corridor-c': 'केंद्रीय लॉबी', 'gf-corridor-n': 'उत्तर गलियारा', 'classroom-101': 'कक्षा 101',
            'classroom-102': 'कक्षा 102', 'library': 'पुस्तकालय (लाइब्रेरी)', 'cafeteria': 'कैफेटेरिया',
            'gf-lift': 'भूतल लिफ्ट', 'gf-stairs': 'भूतल सीढ़ियाँ', 'gf-ramp': 'बाहरी रैंप भूतल',
            'ff-lift': 'प्रथम तल लिफ्ट', 'ff-stairs': 'प्रथम तल सीढ़ियाँ', 'ff-ramp': 'बाहरी रैंप प्रथम तल',
            'ff-corridor-n': 'उत्तर गलियारा प्रथम तल', 'ff-corridor-c': 'केंद्रीय गलियारा प्रथम तल',
            'ff-corridor-s': 'दक्षिण गलियारा प्रथम तल', 'lab-201': 'कंप्यूटर लैब 201',
            'lab-202': 'इलेक्ट्रॉनिक्स लैब 202', 'seminar-hall': 'सेमिनार हॉल', 'faculty-office': 'फैकल्टी कार्यालय',
        },
        te: {
            'main-gate': 'ప్రధాన ద్వారం (మెయిన్ గేట్)', 'side-entrance': 'సైడ్ ప్రవేశ ద్వారం', 'gf-corridor-s': 'దక్షిణ కారిడార్',
            'gf-corridor-c': 'సెంట్రల్ లాబీ', 'gf-corridor-n': 'ఉత్తర కారిడార్', 'classroom-101': 'తరగతి గది 101',
            'classroom-102': 'తరగతి గది 102', 'library': 'లైబ్రరీ', 'cafeteria': 'కెఫెటేరియా',
            'gf-lift': 'లిఫ్ట్ గ్రౌండ్ ఫ్లోర్', 'gf-stairs': 'మెట్లు గ్రౌండ్ ఫ్లోర్', 'gf-ramp': 'అవుట్‌డోర్ ర్యాంప్ గ్రౌండ్ ఫ్లోర్',
            'ff-lift': 'లిఫ్ట్ మొదటి అంతస్తు', 'ff-stairs': 'మెట్లు మొదటి అంతస్తు', 'ff-ramp': 'అవుట్‌డోర్ ర్యాంప్ మొదటి అంతస్తు',
            'ff-corridor-n': 'ఉత్తర కారిడార్ మొదటి అంతస్తు', 'ff-corridor-c': 'సెంట్రల్ కారిడార్ మొదటి అంతస్తు',
            'ff-corridor-s': 'దక్షిణ కారిడార్ మొదటి అంతస్తు', 'lab-201': 'కంప్యూటర్ ల్యాబ్ 201',
            'lab-202': 'ఎలక్ట్రానిక్స్ ల్యాబ్ 202', 'seminar-hall': 'సెమినార్ హాల్', 'faculty-office': 'ఫ్యాకల్టీ కార్యాలయం',
        },
    };

    const EDGE_TYPE_LABELS = {
        en: { path: 'walkway', corridor: 'corridor', door: 'doorway', lift: 'passenger lift', stairs: 'staircase', ramp: 'accessible ramp' },
        hi: { path: 'पैदल रास्ता', corridor: 'गलियारा', door: 'प्रवेश द्वार', lift: 'यात्री लिफ्ट', stairs: 'सीढ़ियाँ', ramp: 'सुलभ रैंप' },
        te: { path: 'నడక మార్గం', corridor: 'కారిడార్', door: 'ద్వారం', lift: 'పాసింజర్ లిఫ్ట్', stairs: 'మెట్లు', ramp: 'ర్యాంప్ మార్గం' },
    };

    const HAZARD_VOICES = {
        en: {
            'person': 'There is a person ahead or approaching. Please slow down.',
            'vehicle-bicycle': 'Warning! A vehicle or bicycle is detected ahead. Please stop immediately.',
            'pole-pillar': 'Warning! A pole or pillar is in your forward path. Please pause.',
            'wall-door': 'Wall or closed door detected ahead. Please stop and check carefully.',
            'construction': 'Warning! A construction barrier is blocking this pathway. Please stop.',
            'floor-object-bag': 'Caution! A bag or object is on the floor ahead. Please stop and check.',
            'pit-hole': 'Possible pit or dark drop-off ahead. Stop and probe carefully with your cane.',
            'rock-debris': 'Warning! A rock or stony debris is on the floor ahead. Please stop and step carefully.',
            'stairs-steps': 'Stairs or steps detected ahead. Please stop and locate the handrail.',
            'water-spill': 'Possible water spill detected ahead. Please stop and assess carefully.',
            'blocked-pathway': 'Warning! This pathway appears blocked ahead. Please stop and request assistance.',
            'unclear': 'The path ahead is unclear or visibility is too low. Please stop and request assistance.',
        },
        hi: {
            'person': 'सावधान! सामने कोई व्यक्ति है या पास आ रहा है। कृपया धीरे चलें।',
            'vehicle-bicycle': 'चेतावनी! आगे वाहन या साइकिल का पता चला है। कृपया तुरंत रुकें।',
            'pole-pillar': 'चेतावनी! आपके रास्ते के सामने खंभा या पिलर है। कृपया रुकें।',
            'wall-door': 'आगे दीवार या बंद दरवाजा है। कृपया रुकें और छड़ी से जांच करें।',
            'construction': 'चेतावनी! निर्माण अवरोध इस रास्ते को रोक रहा है। कृपया रुकें।',
            'floor-object-bag': 'सावधान! आगे फर्श पर बैग या कोई वस्तु रखी है। कृपया रुकें और जांच करें।',
            'pit-hole': 'आगे संभावित गड्ढा या असमान सतह हो सकती है। कृपया रुकें और छड़ी से सावधानीपूर्वक जांचें।',
            'rock-debris': 'चेतावनी! आगे फर्श पर पत्थर या मलबा पड़ा है। कृपया रुकें और सावधानी से कदम रखें।',
            'stairs-steps': 'आगे सीढ़ियाँ हैं। कृपया रुकें और रेलिंग पकड़ें।',
            'water-spill': 'सावधान! आगे पानी या तरल फैला हो सकता है। कृपया रुकें और जांच करें।',
            'blocked-pathway': 'चेतावनी! यह रास्ता आगे बंद प्रतीत होता है। कृपया रुकें और सहायता माँगें।',
            'unclear': 'आगे का रास्ता स्पष्ट नहीं है या रोशनी बहुत कम है। कृपया रुकें और सहायता माँगें।',
        },
        te: {
            'person': 'హెచ్చరిక! ముందు ఒక వ్యక్తి ఉన్నారు లేదా దగ్గరకు వస్తున్నారు. దయచేసి నెమ్మదిగా నడవండి.',
            'vehicle-bicycle': 'ప్రమాద హెచ్చరిక! ముందు వాహనం లేదా సైకిల్ గుర్తించబడింది. దయచేసి వెంటనే ఆగండి.',
            'pole-pillar': 'హెచ్చరిక! మీ ముందు దారిలో స్తంభం ఉంది. దయచేసి ఆగండి.',
            'wall-door': 'ముందు గోడ లేదా మూసిన తలుపు ఉంది. దయచేసి ఆగి కర్రతో సరిచూడండి.',
            'construction': 'హెచ్చరిక! నిర్మాణ అడ్డంకి ఈ దారిని మూసివేస్తోంది. దయచేసి ఆగండి.',
            'floor-object-bag': 'జాగ్రత్త! ముందు నేలపై బ్యాగ్ లేదా వస్తువు ఉంది. దయచేసి ఆగి తనిఖీ చేయండి.',
            'pit-hole': 'ముందు గుంత లేదా ఎత్తుపల్లాలు ఉండవచ్చు. ఆగి మీ కర్రతో జాగ్రత్తగా పరీక్షించండి.',
            'rock-debris': 'హెచ్చరిక! ముందు నేలపై రాయి లేదా రాళ్లు ఉన్నాయి. దయచేసి ఆగి జాగ్రత్తగా అడుగు వేయండి.',
            'stairs-steps': 'ముందు మెట్లు ఉన్నాయి. దయచేసి ఆగి హ్యాండ్‌రెయిల్‌ను పట్టుకోండి.',
            'water-spill': 'హెచ్చరిక! ముందు నీరు లేదా ద్రవం పడి ఉండవచ్చు. దయచేసి ఆగి పరిశీలించండి.',
            'blocked-pathway': 'హెచ్చరిక! ఈ మార్గం ముందు మూసివేయబడినట్లు ఉంది. దయచేసి ఆగి సహాయం అడగండి.',
            'unclear': 'ముందు మార్గం స్పష్టంగా లేదు లేదా వెలుతురు చాలా తక్కువగా ఉంది. దయచేసి ఆగి సహాయం అడగండి.',
        },
    };

    const I18N = {
        en: {
            previewVoice: 'English',
            confirmedMessage: 'English language is selected. Blind navigation is ready to use.',
            confirmLangFirst: 'Please hold the Power button for 2 seconds first to confirm your selected language.',
            cameraEnabled: 'Live camera enabled.',
            cameraStopped: 'Live camera stopped.',
            cameraUnavailable: 'Camera access is unavailable in this browser context. Use photo capture or prototype simulator.',
            cameraNeedsHttps: 'Live video needs HTTPS (like Vercel) or localhost; this page is opened over plain HTTP. Tap Open Phone Camera below to capture & scan a photo right now.',
            cameraInAppBrowser: 'Your QR or in-app mini browser blocked live camera streaming. Choose Open in Chrome or Safari, or tap Open Phone Camera below.',
            cameraBusy: 'Rear camera is busy in another app (such as a QR scanner). Close the scanner and retry, or tap Open Phone Camera.',
            cameraNotFound: 'No camera hardware was detected in this browser. Tap Open Phone Camera or use the prototype simulator.',
            cameraDenied: 'Camera permission was denied. Enable camera access in browser site settings or tap Open Phone Camera.',
            startedNav: 'Started navigation.',
            stoppedNav: 'Stopped navigation.',
            startNavPrefix: (dest, dist) => `Started navigation. Guiding to ${dest}, total distance ${dist} meters. `,
            stepPrefix: (i, n) => `Step ${i} of ${n}. `,
            stepInstruction: (edgeTypeLabel, dist, nextName) => `Follow ${edgeTypeLabel} ahead for ${dist} meters toward ${nextName}.`,
            stairsCaution: ' Caution: Staircase directly ahead on this segment. Locate the handrail carefully.',
            tightDoor: (w) => ` Tight doorway ahead, ${w} centimeters wide.`,
            verifiedAdvisory: (txt) => ` Verified obstacle advisory on this segment: ${txt}.`,
            alreadyArrived: (dest) => `You are already at ${dest}.`,
            arrivedComplete: (dest) => `You have arrived at your destination, ${dest}. Navigation complete.`,
            noSafeRoute: (dest) => `Your path to ${dest} may be blocked, and no verified safe alternative route is available. Please wait and request assistance.`,
            altAvailable: (warn, via) => `${warn} A verified alternative campus route is available via ${via}. Follow the verified pathway.`,
            blockedWaitHelp: (warn) => `${warn} Your path may be blocked and no verified alternative can be confirmed. Please wait and request assistance.`,
            adminResync: 'Campus infrastructure status updated by administrator. Recalculating verified route safety.',
            selectedDest: (name) => `Selected ${name}.`,
            startNavBeforeStep: 'Start navigation first before advancing steps.',
            manualReportDisabled: 'Manual obstacle reporting is disabled. Detected obstacles are sent directly to the administrator.',
            emergencyMsg: (loc) => `Emergency assistance requested. Your location at ${loc} has been logged for campus support. Please wait safely where you are.`,
            voiceOn: 'Voice guidance enabled.',
            voiceOff: 'Voice guidance muted.',
            sttUnavailable: 'Speech recognition is unavailable in this browser. Use destination buttons or hold controls.',
            sttUnmatched: (t) => `Heard ${t}, no matching command or destination found.`,
            destSetCheck: (name) => `Destination set to ${name}. Checking safe route.`,
            reopenLangPrompt: 'Select the language. English, Hindi, Telugu. Use volume up or down buttons, then hold power for 2 seconds.',
            approxDistPrefix: (m) => ` Estimated distance about ${m} meters ahead.`,
            stepAside: (side) => ` Take two careful steps to the ${side} side to pass beside it.`,
        },
        hi: {
            previewVoice: 'हिन्दी',
            confirmedMessage: 'हिन्दी भाषा चुनी गई है। ब्लाइंड नेविगेशन उपयोग के लिए तैयार है।',
            confirmLangFirst: 'कृपया पहले अपनी भाषा चुनने के लिए पावर बटन को 2 सेकंड तक दबाए रखें।',
            cameraEnabled: 'लाइव कैमरा चालू हो गया है।',
            cameraStopped: 'लाइव कैमरा बंद कर दिया गया है।',
            cameraUnavailable: 'इस ब्राउज़र में लाइव कैमरा उपलब्ध नहीं है। फोटो अपलोड या प्रोटोटाइप सिम्युलेटर का उपयोग करें।',
            cameraNeedsHttps: 'लाइव वीडियो के लिए HTTPS (जैसे Vercel) आवश्यक है; यह पेज HTTP पर खुला है। अभी फोटो लेने के लिए नीचे कैमरा फोटो बटन दबाएँ।',
            cameraInAppBrowser: 'इस इन-ऐप ब्राउज़र में लाइव कैमरा अवरुद्ध है। Chrome या Safari में खोलें, या नीचे फोटो कैप्चर का उपयोग करें।',
            cameraBusy: 'कैमरा दूसरे ऐप (जैसे QR स्कैनर) में व्यस्त है। फिर से प्रयास करें या फोटो कैप्चर दबाएँ।',
            cameraNotFound: 'इस डिवाइस में कैमरा नहीं मिला। फोटो कैप्चर या प्रोटोटाइप सिम्युलेटर का उपयोग करें।',
            cameraDenied: 'कैमरा अनुमति अस्वीकृत हुई। कृपया अनुमति दें या फोटो अपलोड का उपयोग करें।',
            startedNav: 'नेविगेशन शुरू हो गया है।',
            stoppedNav: 'नेविगेशन रोक दिया गया है।',
            startNavPrefix: (dest, dist) => `नेविगेशन शुरू हो गया है। गंतव्य ${dest}, कुल दूरी ${dist} मीटर। `,
            stepPrefix: (i, n) => `चरण ${i} में से ${n}। `,
            stepInstruction: (edgeTypeLabel, dist, nextName) => `${nextName} की ओर ${edgeTypeLabel} पर ${dist} मीटर सीधे आगे बढ़ें।`,
            stairsCaution: ' सावधान! इस हिस्से में सीढ़ियाँ हैं। कृपया रेलिंग पकड़कर सावधानी से चलें।',
            tightDoor: (w) => ` आगे संकरा दरवाज़ा है, चौड़ाई ${w} सेंटीमीटर।`,
            verifiedAdvisory: (txt) => ` इस मार्ग पर सत्यापित बाधा चेतावनी है: ${txt}।`,
            alreadyArrived: (dest) => `आप पहले से ही ${dest} पर हैं।`,
            arrivedComplete: (dest) => `आप अपने गंतव्य ${dest} पर पहुँच गए हैं। नेविगेशन पूरा हुआ।`,
            noSafeRoute: (dest) => `${dest} का रास्ता अवरुद्ध हो सकता है और कोई सत्यापित सुरक्षित वैकल्पिक मार्ग उपलब्ध नहीं है। कृपया रुकें और सहायता माँगें।`,
            altAvailable: (warn, via) => `${warn} एक सत्यापित वैकल्पिक मार्ग ${via} के माध्यम से उपलब्ध है। कृपया सत्यापित मार्ग का अनुसरण करें।`,
            blockedWaitHelp: (warn) => `${warn} आपका रास्ता अवरुद्ध हो सकता है और किसी सुरक्षित वैकल्पिक मार्ग की पुष्टि नहीं हुई है। कृपया प्रतीक्षा करें और सहायता माँगें।`,
            adminResync: 'प्रशासक द्वारा परिसर मार्ग स्थिति अपडेट की गई है। सुरक्षित मार्ग की फिर से गणना की जा रही है।',
            selectedDest: (name) => `${name} चुना गया है।`,
            startNavBeforeStep: 'आगे बढ़ने से पहले कृपया नेविगेशन शुरू करें।',
            manualReportDisabled: 'मैनुअल रिपोर्टिंग बंद है। कैमरे द्वारा पाई गई बाधाएँ सीधे एडमिन को भेजी जाती हैं।',
            emergencyMsg: (loc) => `आपातकालीन सहायता अनुरोध भेजा गया है। ${loc} पर आपका स्थान दर्ज कर लिया गया है। कृपया वहीं सुरक्षित प्रतीक्षा करें।`,
            voiceOn: 'आवाज़ मार्गदर्शन चालू है।',
            voiceOff: 'आवाज़ मार्गदर्शन बंद किया गया है।',
            sttUnavailable: 'इस ब्राउज़र में वॉइस पहचान उपलब्ध नहीं है। कृपया बड़े बटन का उपयोग करें।',
            sttUnmatched: (t) => `"${t}" सुना गया, लेकिन कोई मिलता जुलता गंतव्य नहीं मिला।`,
            destSetCheck: (name) => `गंतव्य ${name} चुना गया है। सुरक्षित मार्ग जांचा जा रहा है।`,
            reopenLangPrompt: 'भाषा चुनें। इंग्लिश, हिन्दी, तेलुगु। बदलने के लिए वॉल्यूम बटन दबाएँ और पक्का करने के लिए पावर बटन 2 सेकंड दबाए रखें।',
            approxDistPrefix: (m) => ` अनुमानित दूरी लगभग ${m} मीटर आगे है।`,
            stepAside: (side) => ` इसके बगल से निकलने के लिए ${side === 'left' ? 'बाईं' : 'दाईं'} ओर दो सावधान कदम चलें।`,
        },
        te: {
            previewVoice: 'తెలుగు',
            confirmedMessage: 'తెలుగు భాష ఎంపిక చేయబడింది. బ్లైండ్ నావిగేషన్ ఉపయోగించడానికి సిద్ధంగా ఉంది.',
            confirmLangFirst: 'దయచేసి మీ భాషను నిర్ధారించడానికి ముందుగా పవర్ బటన్‌ను 2 సెకన్ల పాటు నొక్కి పట్టుకోండి.',
            cameraEnabled: 'లైవ్ కెమెరా ప్రారంభించబడింది.',
            cameraStopped: 'లైవ్ కెమెరా ఆపివేయబడింది.',
            cameraUnavailable: 'ఈ బ్రౌజర్‌లో లైవ్ కెమెరా అందుబాటులో లేదు. ఫోటో అప్‌లోడ్ లేదా ప్రోటోటైప్ సిమ్యులేటర్‌ని ఉపయోగించండి.',
            cameraNeedsHttps: 'లైవ్ వీడియో కోసం HTTPS (Vercel వంటిది) లేదా localhost అవసరం; ఇది HTTP లో ఉంది. ఫోటో తీయడానికి క్రింద ఉన్న ఫోటో బటన్ నొక్కండి.',
            cameraInAppBrowser: 'ఈ యాప్ లోపలి బ్రౌజర్ లైవ్ కెమెరాను నిలిపివేసింది. Chrome లేదా Safari లో తెరవండి, లేదా ఫోటో బటన్ నొక్కండి.',
            cameraBusy: 'కెమెరా మరో యాప్‌లో (ఉదా. QR స్కానర్) ఉపయోగంలో ఉంది. మళ్లీ ప్రయత్నించండి లేదా ఫోటో తీయండి.',
            cameraNotFound: 'ఈ పరికరంలో కెమెరా కనుగొనబడలేదు. ఫోటో అప్‌లోడ్ లేదా ప్రోటోటైప్ సిమ్యులేటర్ ఉపయోగించండి.',
            cameraDenied: 'కెమెరా అనుమతి నిరాకరించబడింది. దయచేసి అనుమతి ఇవ్వండి లేదా ఫోటో తీయండి.',
            startedNav: 'నావిగేషన్ ప్రారంభమైంది.',
            stoppedNav: 'నావిగేషన్ ఆపివేయబడింది.',
            startNavPrefix: (dest, dist) => `నావిగేషన్ ప్రారంభమైంది. గమ్యస్థానం ${dest}, మొత్తం దూరం ${dist} మీటర్లు. `,
            stepPrefix: (i, n) => `దశ ${i} / ${n}. `,
            stepInstruction: (edgeTypeLabel, dist, nextName) => `${nextName} వైపు ${edgeTypeLabel} ద్వారా ${dist} మీటర్లు ముందుకు నడవండి.`,
            stairsCaution: ' జాగ్రత్త! ఈ మార్గంలో మెట్లు ఉన్నాయి. దయచేసి హ్యాండ్‌రెయిల్ పట్టుకొని జాగ్రత్తగా నడవండి.',
            tightDoor: (w) => ` ముందు ఇరుకైన ద్వారం ఉంది, వెడల్పు ${w} సెంటీమీటర్లు.`,
            verifiedAdvisory: (txt) => ` ఈ మార్గంలో నిర్ధారించబడిన అడ్డంకి హెచ్చరిక ఉంది: ${txt}.`,
            alreadyArrived: (dest) => `మీరు ఇప్పటికే ${dest} వద్ద ఉన్నారు.`,
            arrivedComplete: (dest) => `మీరు మీ గమ్యస్థానం ${dest} వద్దకు చేరుకున్నారు. నావిగేషన్ పూర్తయింది.`,
            noSafeRoute: (dest) => `${dest} వెళ్లే దారి మూసివేయబడి ఉండవచ్చు, సురక్షిత ప్రత్యామ్నాయ మార్గం అందుబాటులో లేదు. దయచేసి ఆగి సహాయం అడగండి.`,
            altAvailable: (warn, via) => `${warn} నిర్ధారించబడిన ప్రత్యామ్నాయ మార్గం ${via} ద్వారా అందుబాటులో ఉంది. దయచేసి ఆ మార్గాన్ని అనుసరించండి.`,
            blockedWaitHelp: (warn) => `${warn} మీ దారి మూసివేయబడి ఉండవచ్చు మరియు సురక్షిత ప్రత్యామ్నాయ మార్గం నిర్ధారించబడలేదు. దయచేసి వేచి ఉండి సహాయం అడగండి.`,
            adminResync: 'నిర్వాహకులు క్యాంపస్ మార్గ సమాచారాన్ని నవీకరించారు. సురక్షిత దారిని మళ్ళీ లెక్కిస్తున్నాము.',
            selectedDest: (name) => `${name} ఎంపిక చేయబడింది.`,
            startNavBeforeStep: 'ముందుకు వెళ్లడానికి ముందుగా నావిగేషన్ ప్రారంభించండి.',
            manualReportDisabled: 'మాన్యువల్ రిపోర్టింగ్ నిలిపివేయబడింది. కెమెరా గుర్తించిన అడ్డంకులు నేరుగా అడ్మిన్‌కు పంపబడతాయి.',
            emergencyMsg: (loc) => `అత్యవసర సహాయం అభ్యర్థించబడింది. ${loc} వద్ద మీ స్థానం నమోదు చేయబడింది. దయచేసి అక్కడే సురక్షితంగా వేచి ఉండండి.`,
            voiceOn: 'వాయిస్ మార్గదర్శకత్వం ఆన్ చేయబడింది.',
            voiceOff: 'వాయిస్ మార్గదర్శకత్వం మ్యూట్ చేయబడింది.',
            sttUnavailable: 'ఈ బ్రౌజర్‌లో వాయిస్ గుర్తింపు అందుబాటులో లేదు. దయచేసి పెద్ద బటన్లను ఉపయోగించండి.',
            sttUnmatched: (t) => `"${t}" వినబడింది, కానీ సరిపోలే గమ్యస్థానం కనుగొనబడలేదు.`,
            destSetCheck: (name) => `గమ్యస్థానం ${name} ఎంపిక చేయబడింది. సురక్షిత మార్గాన్ని తనిఖీ చేస్తున్నాము.`,
            reopenLangPrompt: 'భాషను ఎంచుకోండి. ఇంగ్లీష్, హిందీ, తెలుగు. మార్చడానికి వాల్యూమ్ బటన్లు నొక్కండి, నిర్ధారించడానికి పవర్ బటన్‌ను 2 సెకన్లు నొక్కి పట్టుకోండి.',
            approxDistPrefix: (m) => ` సుమారు ${m} మీటర్ల దూరంలో ఉంది.`,
            stepAside: (side) => ` దాని పక్క నుండి వెళ్ళడానికి ${side === 'left' ? 'ఎడమ' : 'కుడి'} వైపుకు రెండు జాగ్రత్త అడుగులు వేయండి.`,
        },
    };

    function getActiveLangConfig() {
        return LANGUAGES[selectedLangIdx] || LANGUAGES[0];
    }

    function tNode(nodeId) {
        const lang = activeLang;
        if (NODE_NAMES_I18N[lang] && NODE_NAMES_I18N[lang][nodeId]) {
            return NODE_NAMES_I18N[lang][nodeId];
        }
        return NODES[nodeId] ? NODES[nodeId].name : nodeId;
    }

    function tEdgeLabel(edge) {
        const map = EDGE_TYPE_LABELS[activeLang] || EDGE_TYPE_LABELS.en;
        return map[edge.type] || edge.label || 'pathway';
    }

    // Age-Group Specific Voice Guidance (Children / Elder / Old People)
    const AGE_GROUPS = ['children', 'elder', 'old'];
    const AGE_GROUP_LABELS = {
        en: { children: 'Children', elder: 'Elder (Adults)', old: 'Old People (60+)' },
        hi: { children: 'बच्चे (Children)', elder: 'बड़े / वयस्क (Elder)', old: 'बुज़ुर्ग (60+)' },
        te: { children: 'పిల్లలు (Children)', elder: 'పెద్దలు (Elder)', old: 'వృద్ధులు (60+)' },
    };
    const AGE_HAZARD_VOICES = {
        children: {
            en: {
                'person': 'Friend, slow down! Someone is right in front of you.',
                'vehicle-bicycle': 'Stop right now! A bike or vehicle is in front of you. Stay safe.',
                'pole-pillar': 'Careful! There is a pole ahead. Stop and wait a moment.',
                'wall-door': 'Stop! There is a wall or closed door ahead. Do not bump into it.',
                'construction': 'Hold on! Work is going on here. Do not go this way.',
                'floor-object-bag': 'Watch your step! A bag is on the floor. Stop so you do not trip.',
                'pit-hole': 'Careful friend! There is a hole ahead. Stop and ask a grown-up.',
                'rock-debris': 'Stop! There is a rock on the ground. Step very carefully.',
                'stairs-steps': 'Steps ahead! Stop and hold the rail or ask an adult for help.',
                'water-spill': 'Watch out! The floor is wet and slippery. Please stop.',
                'blocked-pathway': 'This path is blocked. Stop here and call a grown-up for help.',
                'unclear': 'It is too dark to see ahead. Stop safely and ask for help.',
            },
            hi: {
                'person': 'दोस्त, धीरे चलो! सामने कोई व्यक्ति खड़ा है।',
                'vehicle-bicycle': 'अभी रुक जाओ! आगे साइकिल या गाड़ी है। सुरक्षित रहो।',
                'pole-pillar': 'सावधान दोस्त! सामने खंभा है। रुक जाओ, टकराना मत।',
                'wall-door': 'रुको! आगे दीवार या बंद दरवाज़ा है। धीरे से जाँचो।',
                'construction': 'रुको! यहाँ काम चल रहा है। इस रास्ते आगे मत जाओ।',
                'floor-object-bag': 'नीचे देखो! फर्श पर बैग रखा है। रुक जाओ ताकि ठोकर न लगे।',
                'pit-hole': 'संभलकर दोस्त! आगे गड्ढा है। रुक जाओ और किसी बड़े को बुलाओ।',
                'rock-debris': 'रुको! जमीन पर पत्थर है। बहुत धीरे कदम रखना।',
                'stairs-steps': 'आगे सीढ़ियाँ हैं! रुको और रेलिंग पकड़ो या किसी बड़े की मदद लो।',
                'water-spill': 'संभलकर! फर्श गीला है और फिसल सकता है। रुक जाओ।',
                'blocked-pathway': 'यह रास्ता बंद है। यहीं रुककर किसी बड़े से मदद माँगो।',
                'unclear': 'आगे अँधेरा है और ठीक से नहीं दिख रहा। सुरक्षित रुको और मदद लो।',
            },
            te: {
                'person': 'చిన్నారి, నెమ్మదిగా నడవండి! ముందు ఒకరు ఉన్నారు.',
                'vehicle-bicycle': 'ఇప్పుడే ఆగండి! ముందు వాహనం లేదా సైకిల్ ఉంది. జాగ్రత్తగా ఉండండి.',
                'pole-pillar': 'జాగ్రత్త చిన్నారి! ముందు స్తంభం ఉంది. తగలకుండా ఆగండి.',
                'wall-door': 'ఆగండి! ముందు గోడ లేదా మూసిన తలుపు ఉంది.',
                'construction': 'ఆగండి! ఇక్కడ పనులు జరుగుతున్నాయి. ఈ దారిలో వెళ్ళకండి.',
                'floor-object-bag': 'కాలు జాగ్రత్త! నేలపై బ్యాగ్ ఉంది. తడబడకుండా ఆగండి.',
                'pit-hole': 'జాగ్రత్త చిన్నారి! ముందు గుంత ఉంది. ఆగి పెద్దవారిని పిలవండి.',
                'rock-debris': 'ఆగండి! నేలపై రాయి ఉంది. చాలా నెమ్మదిగా అడుగు వేయండి.',
                'stairs-steps': 'ముందు మెట్లు ఉన్నాయి! ఆగి హ్యాండ్‌రెయిల్ పట్టుకోండి లేదా పెద్దవారి సహాయం తీసుకోండి.',
                'water-spill': 'జాగ్రత్త! నేల తడిగా ఉంది, జారుతుంది. ఆగండి.',
                'blocked-pathway': 'ఈ దారి మూసి ఉంది. ఇక్కడే ఆగి పెద్దవారిని సహాయం అడగండి.',
                'unclear': 'ముందు చీకటిగా ఉంది. సురక్షితంగా ఆగి సహాయం అడగండి.',
            },
        },
        old: {
            en: {
                'person': 'Please slow down gently. There is a person ahead. Take your time and walk safely.',
                'vehicle-bicycle': 'Please stop safely. A vehicle or bicycle is ahead. Stand steady until it clears.',
                'pole-pillar': 'Please pause gently. A pole is ahead on your path. Take your time going around it.',
                'wall-door': 'Please stop slowly. There is a wall or closed door ahead. Check gently with your cane.',
                'construction': 'Please stop. There is construction work blocking this way. Wait safely and ask for help.',
                'floor-object-bag': 'Please mind your footing. A bag or object is on the floor ahead. Pause before stepping.',
                'pit-hole': 'Please stop carefully. There may be a pit or drop-off ahead. Probe slowly with your cane and hold support.',
                'rock-debris': 'Please take great care. Stones are on the floor ahead. Pause and steady yourself.',
                'stairs-steps': 'Stairs are ahead. Please stop, take a breath, and hold the handrail firmly with both hands if needed.',
                'water-spill': 'Please stop slowly. The floor ahead may be wet and slippery. Avoid stepping onto it.',
                'blocked-pathway': 'This pathway is blocked ahead. Please stop safely, rest if needed, and request assistance.',
                'unclear': 'Visibility ahead is very low. Please stop safely and ask someone nearby for support.',
            },
            hi: {
                'person': 'कृपया आराम से धीरे चलें। आगे एक व्यक्ति हैं। अपना समय लें और सुरक्षित बढ़ें।',
                'vehicle-bicycle': 'कृपया सुरक्षित रुक जाएँ। आगे वाहन या साइकिल है। जब तक रास्ता साफ न हो, स्थिर खड़े रहें।',
                'pole-pillar': 'कृपया आराम से रुकें। आगे रास्ते में खंभा है। धीरे से इसके बगल से निकलें।',
                'wall-door': 'कृपया धीरे रुकें। आगे दीवार या बंद दरवाज़ा है। अपनी छड़ी से आराम से जाँच लें।',
                'construction': 'कृपया रुकें। आगे निर्माण कार्य से रास्ता बंद है। सुरक्षित खड़े रहें और मदद माँगें।',
                'floor-object-bag': 'कृपया कदम संभालकर रखें। आगे फर्श पर बैग रखा है। रुककर आराम से देख लें।',
                'pit-hole': 'कृपया बहुत सावधानी से रुकें। आगे गड्ढा हो सकता है। छड़ी से धीरे से जाँचें और सहारा थामें।',
                'rock-debris': 'कृपया ध्यान दें। आगे फर्श पर पत्थर पड़े हैं। रुककर संतुलन बनाएँ।',
                'stairs-steps': 'आगे सीढ़ियाँ हैं। कृपया रुकें, आराम से रेलिंग मज़बूती से पकड़ें।',
                'water-spill': 'कृपया धीरे रुकें। आगे फर्श गीला और फिसलन भरा हो सकता है। उस पर पैर न रखें।',
                'blocked-pathway': 'आगे रास्ता बंद है। कृपया सुरक्षित रुकें और पास में सहायता माँगें।',
                'unclear': 'आगे रास्ता स्पष्ट नहीं दिख रहा। कृपया सुरक्षित रुक जाएँ और सहायता लें।',
            },
            te: {
                'person': 'దయచేసి ప్రశాంతంగా నెమ్మదిగా నడవండి. ముందు ఒక వ్యక్తి ఉన్నారు. సురక్షితంగా ముందుకు వెళ్ళండి.',
                'vehicle-bicycle': 'దయచేసి సురక్షితంగా ఆగండి. ముందు వాహనం లేదా సైకిల్ ఉంది. దారి ఖాళీ అయ్యే వరకు ఆగండి.',
                'pole-pillar': 'దయచేసి నెమ్మదిగా ఆగండి. ముందు దారిలో స్తంభం ఉంది. కంగారు పడకుండా పక్క నుండి వెళ్ళండి.',
                'wall-door': 'దయచేసి నెమ్మదిగా ఆగండి. ముందు గోడ లేదా మూసిన తలుపు ఉంది. మీ కర్రతో మెల్లగా తనిఖీ చేయండి.',
                'construction': 'దయచేసి ఆగండి. ఇక్కడ నిర్మాణ పనుల వల్ల దారి మూసి ఉంది. సురక్షితంగా ఆగి సహాయం అడగండి.',
                'floor-object-bag': 'దయచేసి అడుగులు జాగ్రత్తగా వేయండి. ముందు నేలపై బ్యాగ్ ఉంది. ఆగి గమనించండి.',
                'pit-hole': 'దయచేసి చాలా జాగ్రత్తగా ఆగండి. ముందు గుంత ఉండవచ్చు. మీ కర్రతో మెల్లగా పరీక్షించి ఆధారం పట్టుకోండి.',
                'rock-debris': 'దయచేసి జాగ్రత్తగా ఉండండి. ముందు నేలపై రాళ్లు ఉన్నాయి. ఆగి స్థిరంగా నిలబడండి.',
                'stairs-steps': 'ముందు మెట్లు ఉన్నాయి. దయచేసి ఆగి, ఊపిరి తీసుకొని, హ్యాండ్‌రెయిల్ గట్టిగా పట్టుకోండి.',
                'water-spill': 'దయచేసి నెమ్మదిగా ఆగండి. ముందు నేల తడిగా, జారేలా ఉండవచ్చు. దానిపై అడుగు వేయకండి.',
                'blocked-pathway': 'ఈ దారి మూసి ఉంది. దయచేసి సురక్షితంగా ఆగి, అవసరమైతే విశ్రాంతి తీసుకొని సహాయం కోరండి.',
                'unclear': 'ముందు వెలుతురు తక్కువగా ఉంది. దయచేసి సురక్షితంగా ఆగి సహాయం అడగండి.',
            },
        },
    };
    const AGE_STEP_ASIDE = {
        children: {
            en: (side) => ` Take two little careful steps to your ${side}.`,
            hi: (side) => ` निकलने के लिए ${side === 'left' ? 'बाईं' : 'दाईं'} तरफ दो छोटे कदम चलो।`,
            te: (side) => ` పక్కకు వెళ్ళడానికి ${side === 'left' ? 'ఎడమ' : 'కుడి'} వైపుకు రెండు చిన్న అడుగులు వేయండి.`,
        },
        old: {
            en: (side) => ` Take two very slow, steady steps to your ${side} side, keeping your balance.`,
            hi: (side) => ` संतुलन रखते हुए ${side === 'left' ? 'बाईं' : 'दाईं'} ओर दो बहुत धीमे और स्थिर कदम लें।`,
            te: (side) => ` సమతుల్యతను కాపాడుకుంటూ ${side === 'left' ? 'ఎడమ' : 'కుడి'} వైపుకు రెండు చాలా నెమ్మదైన, స్థిరమైన అడుగులు వేయండి.`,
        },
    };
    const AGE_NAV_EXTRA = {
        children: {
            en: ' Have a safe trip!',
            hi: ' सुरक्षित यात्रा!',
            te: ' సురక్షితంగా వెళ్ళండి!',
        },
        old: {
            en: ' Walk slowly and take your time.',
            hi: ' आराम से धीरे चलें और अपना समय लें।',
            te: ' నెమ్మదిగా, కంగారు పడకుండా నడవండి.',
        },
    };
    const AGE_VOICE_PREVIEW = {
        children: {
            en: 'Hi friend! Children voice mode is active. I will speak gently with simple, easy words to keep you safe.',
            hi: 'नमस्ते दोस्त! बच्चों का वॉइस मोड चालू है। मैं आसान और प्यारे शब्दों में धीरे बोलूँगी ताकि तुम सुरक्षित रहो।',
            te: 'హాయ్ చిన్నారి! పిల్లల వాయిస్ మోడ్ ఆన్ అయింది. నేను సులభమైన, స్నేహపూర్వక మాటలతో నెమ్మదిగా చెబుతాను.',
        },
        elder: {
            en: 'Elder adult voice mode is active at a clear, normal speaking pace.',
            hi: 'बड़े वयस्क वॉइस मोड चालू है। निर्देश स्पष्ट और सामान्य गति में दिए जाएँगे।',
            te: 'పెద్దల వాయిస్ మోడ్ ఆన్ అయింది. స్పష్టమైన సాధారణ వేగంతో సూచనలు ఇస్తాను.',
        },
        old: {
            en: 'Old people voice mode is active. I will speak extra slowly, patiently, and calmly so you can walk comfortably and safely.',
            hi: 'बुज़ुर्ग वॉइस मोड चालू है। मैं बहुत धीरे, शांत और स्पष्ट आवाज़ में मार्गदर्शन करूँगी ताकि आप सुरक्षित चल सकें।',
            te: 'వృద్ధుల వాయిస్ మోడ్ ఆన్ అయింది. మీరు సురక్షితంగా నడవడానికి నేను చాలా నెమ్మదిగా, ప్రశాంతంగా చెబుతాను.',
        },
    };

    function getAgeVoiceTuning(langCode, priority) {
        if (window.AccessRouteI18n && window.AccessRouteI18n.getVoiceTuning) {
            return window.AccessRouteI18n.getVoiceTuning(langCode, activeAgeGroup, priority === 'critical' || priority === 'high');
        }
        const fallback = {
            children: { en: 0.85, hi: 0.82, te: 0.68, pitch: 1.18 },
            elder: { en: 0.94, hi: 0.94, te: 0.72, pitch: 1.0 },
            old: { en: 0.72, hi: 0.70, te: 0.60, pitch: 0.92 },
        }[activeAgeGroup] || { en: 0.94, hi: 0.94, te: 0.72, pitch: 1.0 };
        return {
            ageGroup: activeAgeGroup,
            rate: (priority === 'critical' && activeAgeGroup === 'elder' && langCode !== 'te') ? 1.02 : (fallback[langCode] || 0.94),
            pitch: fallback.pitch,
        };
    }

    function tHazardVoice(category, isUnclear) {
        const agePack = AGE_HAZARD_VOICES[activeAgeGroup] && AGE_HAZARD_VOICES[activeAgeGroup][activeLang];
        if (agePack) {
            if (isUnclear && agePack.unclear) return agePack.unclear;
            if (agePack[category]) return agePack[category];
        }
        const dict = HAZARD_VOICES[activeLang] || HAZARD_VOICES.en;
        if (isUnclear) return dict.unclear;
        return dict[category] || dict['blocked-pathway'];
    }

    function tStepAside(side) {
        const ageFn = AGE_STEP_ASIDE[activeAgeGroup] && AGE_STEP_ASIDE[activeAgeGroup][activeLang];
        if (ageFn) return ageFn(side);
        return (I18N[activeLang] || I18N.en).stepAside(side);
    }

    function tAgeNavSuffix() {
        return (AGE_NAV_EXTRA[activeAgeGroup] && AGE_NAV_EXTRA[activeAgeGroup][activeLang]) || '';
    }

    // ============================================================
    // 2. MODULE STATE
    // ============================================================

    let NODES = JSON.parse(JSON.stringify(Shared.FALLBACK_NODES));
    let EDGES = JSON.parse(JSON.stringify(Shared.FALLBACK_EDGES));
    let VERIFIED_HAZARDS = [];
    const activeBarriers = new Map(); // Blind Navigator Map barriers ONLY (never Wheelchair barriers)
    let dualMaps = null;
    let blindMemory = { reports: [], warnings: [] };
    let backendOnline = false;

    let selectedLangIdx = 0;       // 0: English, 1: Hindi, 2: Telugu
    let activeLang = 'en';         // Confirmed TTS & instructions language
    let languageConfirmed = false; // Gate unlocked after 2s Power hold confirmation
    let activeAgeGroup = (window.AccessRouteI18n && window.AccessRouteI18n.getAgeGroup) ? window.AccessRouteI18n.getAgeGroup() : 'elder';

    let voiceEnabled = true;
    let navActive = false;
    let cameraActive = false;
    let simModeActive = false;
    let currentRoute = null;
    let currentStepIdx = 0;
    let lastInstruction = 'Select the language. English, Hindi, Telugu.';
    let lastBarrierSig = '';

    let mediaStream = null;
    let cvInterval = null;
    let cvInFlight = false;
    let cocoModel = null;
    let cocoState = 'not-loaded';

    const warnedWarnings = new Set();       // Tracks hazards already warned in current encounter
    const suppressedLogOnce = new Set();    // Prevents repeated "[SUPPRESSED]" spam in log
    let clearFramesStreak = 0;
    const CLEAR_RESET_STREAK = 3;           // Consecutive clear frames needed before re-arming alerts
    let pendingSpeakTimer = null;
    // Blind Navigation ONLY reports floor Pit, Rock, or Fluids; all other categories warn user locally ONLY
    const REPORTABLE_BLIND_CATEGORIES = Shared.REPORTABLE_BLIND_CATEGORIES || new Set(['pit-hole', 'rock-debris', 'water-spill']);
    function isWarnOnlyCategory(cat) {
        return !REPORTABLE_BLIND_CATEGORIES.has(cat);
    }

    function resetWarningLatch() {
        warnedWarnings.clear();
        suppressedLogOnce.clear();
        clearFramesStreak = 0;
    }

    // ============================================================
    // TELUGU PHONETIC FALLBACK (guarantees audible Telugu speech even
    // when Chrome/Windows lacks a local te-IN system voice pack)
    // ============================================================

    const TE_VOWELS = {
        'అ': 'a', 'ఆ': 'aa', 'ఇ': 'i', 'ఈ': 'ee', 'ఉ': 'u', 'ఊ': 'oo',
        'ఋ': 'ru', 'ఎ': 'e', 'ఏ': 'ay', 'ఐ': 'ai', 'ఒ': 'o', 'ఓ': 'oh', 'ఔ': 'au',
    };
    const TE_CONS = {
        'క': 'k', 'ఖ': 'kh', 'గ': 'g', 'ఘ': 'gh', 'ఙ': 'ng',
        'చ': 'ch', 'ఛ': 'chh', 'జ': 'j', 'ఝ': 'jh', 'ఞ': 'ny',
        'ట': 't', 'ఠ': 'th', 'డ': 'd', 'ఢ': 'dh', 'ణ': 'n',
        'త': 't', 'థ': 'th', 'ద': 'd', 'ధ': 'dh', 'న': 'n',
        'ప': 'p', 'ఫ': 'ph', 'బ': 'b', 'భ': 'bh', 'మ': 'm',
        'య': 'y', 'ర': 'r', 'ఱ': 'r', 'ల': 'l', 'ళ': 'l', 'వ': 'v',
        'శ': 'sh', 'ష': 'sh', 'స': 's', 'హ': 'h',
    };
    const TE_MATRAS = {
        'ా': 'aa', 'ి': 'i', 'ీ': 'ee', 'ు': 'u', 'ూ': 'oo', 'ృ': 'ru',
        'ె': 'e', 'ే': 'ay', 'ై': 'ai', 'ొ': 'o', 'ో': 'oh', 'ౌ': 'au', '్': '',
    };
    const TE_MODS = { 'ం': 'm', 'ః': 'ha', 'ఁ': 'n' };

    function transliterateTeluguToPhonetic(input) {
        if (!/[\u0C00-\u0C7F]/.test(input)) return input;
        let out = '';
        for (let i = 0; i < input.length; i++) {
            const ch = input[i];
            if (TE_VOWELS[ch]) {
                out += TE_VOWELS[ch];
            } else if (TE_CONS[ch]) {
                const next = input[i + 1];
                if (next !== undefined && TE_MATRAS[next] !== undefined) {
                    out += TE_CONS[ch] + TE_MATRAS[next];
                    i++;
                } else {
                    out += TE_CONS[ch] + 'a';
                }
            } else if (TE_MATRAS[ch] !== undefined) {
                out += TE_MATRAS[ch];
            } else if (TE_MODS[ch]) {
                out += TE_MODS[ch];
            } else {
                out += ch;
            }
        }
        return out
            .replace(/\s+/g, ' ')
            .replace(/bhaasha/g, 'bhaashaa')
            .replace(/blaind/g, 'blind')
            .replace(/naavigayshan/g, 'navigation')
            .replace(/kemayraa/g, 'camera')
            .replace(/laiv/g, 'live')
            .replace(/praarambh/g, 'praarambh')
            .trim();
    }

    const frameBufferCanvas = document.createElement('canvas');
    frameBufferCanvas.width = 480;
    frameBufferCanvas.height = 340;
    const frameBufferCtx = frameBufferCanvas.getContext('2d', { willReadFrequently: true });

    // ============================================================
    // 3. AUDIO CHIMES & LOCALIZED WEB SPEECH TTS
    // ============================================================

    function playTone(type) {
        if (!voiceEnabled) return;
        try {
            const Ctx = window.AudioContext || window.webkitAudioContext;
            if (!Ctx) return;
            const ctx = new Ctx();
            const osc = ctx.createOscillator();
            const gain = ctx.createGain();
            osc.connect(gain);
            gain.connect(ctx.destination);
            const now = ctx.currentTime;
            if (type === 'critical') {
                osc.type = 'triangle';
                osc.frequency.setValueAtTime(660, now);
                osc.frequency.setValueAtTime(520, now + 0.12);
                gain.gain.setValueAtTime(0.14, now);
                gain.gain.exponentialRampToValueAtTime(0.001, now + 0.30);
                osc.start(now);
                osc.stop(now + 0.32);
            } else {
                osc.type = 'sine';
                osc.frequency.setValueAtTime(520, now);
                gain.gain.setValueAtTime(0.08, now);
                gain.gain.exponentialRampToValueAtTime(0.001, now + 0.16);
                osc.start(now);
                osc.stop(now + 0.18);
            }
            setTimeout(() => ctx.close().catch(() => {}), 500);
        } catch (e) {}
    }

    function appendVoiceLog(text, tag = 'NAV') {
        const log = $('#vr-voice-log');
        if (!log) return;
        const entry = document.createElement('div');
        entry.className = `vr-log-entry tag-${tag.toLowerCase()}`;
        const ts = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
        entry.innerHTML = `<span class="vr-log-time">[${ts}]</span> <span class="vr-log-tag">[${tag}]</span> <span>${text}</span>`;
        log.prepend(entry);
        while (log.children.length > 25) log.removeChild(log.lastChild);
    }

    const FEMALE_VOICE_RE = /\b(female|woman|girl|heera|zira|shruti|swara|neerja|kalpana|veena|lekha|hazel|susan|samantha|karen|moira|aria|jenny)\b|-tef\b|-hif\b|-enf\b/i;
    const MALE_VOICE_RE = /\b(male|man|ravi|mohan|madhur|prabhat|hemant|david|mark|george|daniel|alex|fred|rishi)\b|-tem\b|-him\b|-enm\b/i;

    function selectVoiceByLang(voices, langCheckFn, preferFemale) {
        const matches = voices.filter(langCheckFn);
        if (!matches.length) return null;
        if (preferFemale) {
            return (
                matches.find(v => FEMALE_VOICE_RE.test(v.name || '')) ||
                matches.find(v => !MALE_VOICE_RE.test(v.name || '')) ||
                matches[0]
            );
        }
        return matches[0];
    }

    function pickBestVoice(speechLang, preferFemale = false) {
        if (!('speechSynthesis' in window)) return null;
        const voices = window.speechSynthesis.getVoices() || [];
        if (!voices.length) return null;
        const exact = selectVoiceByLang(
            voices,
            v => v.lang && v.lang.toLowerCase() === speechLang.toLowerCase(),
            preferFemale
        );
        if (exact) return exact;
        const prefix = speechLang.split('-')[0].toLowerCase();
        return selectVoiceByLang(
            voices,
            v => v.lang && v.lang.toLowerCase().startsWith(prefix),
            preferFemale
        );
    }

    function pickIndianFallbackVoice(preferFemale = false) {
        if (!('speechSynthesis' in window)) return null;
        const voices = window.speechSynthesis.getVoices() || [];
        return (
            selectVoiceByLang(voices, v => v.lang && v.lang.toLowerCase() === 'en-in', preferFemale) ||
            selectVoiceByLang(voices, v => v.lang && v.lang.toLowerCase().startsWith('en'), preferFemale) ||
            selectVoiceByLang(voices, () => true, preferFemale) ||
            null
        );
    }

    function speak(text, opts = {}) {
        const {
            priority = 'nav',
            cooldownKey = null,
            rememberInstruction = false,
            langOverride = null,
            forceSpeak = false,
        } = opts;
        const now = Date.now();
        const langCode = langOverride || activeLang;
        const langCfg = LANGUAGES.find(l => l.code === langCode) || LANGUAGES[0];

        if (cooldownKey) {
            if (warnedWarnings.has(cooldownKey)) {
                if (!suppressedLogOnce.has(cooldownKey)) {
                    suppressedLogOnce.add(cooldownKey);
                    appendVoiceLog(`(Warned once already for "${cooldownKey}" — repeat alerts suppressed)`, 'SUPPRESSED');
                }
                return false;
            }
            warnedWarnings.add(cooldownKey);
        }

        if (rememberInstruction) lastInstruction = text;
        const logTag = `${langCfg.shortLabel}-${priority === 'critical' ? 'ALERT' : 'VOICE'}`;
        appendVoiceLog(text, logTag);

        if (!voiceEnabled && !forceSpeak) return true;

        if (priority === 'critical' || priority === 'high') playTone('critical');
        else if (priority === 'nav') playTone('nav');

        if ('speechSynthesis' in window) {
            const preferFemale = langCode === 'te';
            const ageTuning = getAgeVoiceTuning(langCode, priority);
            const speechRate = ageTuning.rate;
            const targetPitch = ageTuning.pitch;

            const dispatchUtter = () => {
                try {
                    const matchedVoice = pickBestVoice(langCfg.speechLang, preferFemale);
                    let spokenText = text;
                    let utterLang = langCfg.speechLang;
                    let selectedVoice = matchedVoice;

                    // If Chrome/OS has no native te-IN voice pack, pronounce phonetic Telugu
                    // using a female en-IN/en voice (e.g. Microsoft Heera) at slow pace.
                    if (!matchedVoice && langCode === 'te') {
                        spokenText = transliterateTeluguToPhonetic(text);
                        const fbVoice = pickIndianFallbackVoice(preferFemale);
                        if (fbVoice) {
                            selectedVoice = fbVoice;
                            utterLang = fbVoice.lang;
                        } else {
                            utterLang = 'en-IN';
                        }
                    }

                    const utter = new SpeechSynthesisUtterance(spokenText);
                    utter.lang = utterLang;
                    if (selectedVoice) utter.voice = selectedVoice;
                    utter.rate = speechRate;
                    const maleTeBoost = (preferFemale && selectedVoice && MALE_VOICE_RE.test(selectedVoice.name || '')) ? 0.15 : 0;
                    utter.pitch = Math.min(1.5, Math.max(0.75, targetPitch + maleTeBoost));

                    const voiceLogEl = $('#vr-voice-log');
                    if (voiceLogEl) {
                        voiceLogEl.dataset.lastTtsVoice = selectedVoice ? selectedVoice.name : utterLang;
                        voiceLogEl.dataset.lastTtsRate = String(speechRate);
                        voiceLogEl.dataset.lastTtsPitch = String(utter.pitch.toFixed(2));
                        voiceLogEl.dataset.lastTtsLang = utterLang;
                        voiceLogEl.dataset.lastAgeGroup = activeAgeGroup;
                    }
                    window.__lastAgeGroup = activeAgeGroup;
                    window.__lastTtsRate = speechRate;
                    window.__lastTtsPitch = utter.pitch;

                    utter.onerror = () => {
                        if (langCode === 'te' && spokenText === text) {
                            const fbUtter = new SpeechSynthesisUtterance(transliterateTeluguToPhonetic(text));
                            const fbVoice = pickIndianFallbackVoice(true);
                            fbUtter.lang = fbVoice ? fbVoice.lang : 'en-IN';
                            fbUtter.rate = 0.72;
                            fbUtter.pitch = 1.02;
                            if (fbVoice) fbUtter.voice = fbVoice;
                            window.speechSynthesis.speak(fbUtter);
                        }
                    };

                    if (window.speechSynthesis.paused) window.speechSynthesis.resume();
                    window.speechSynthesis.speak(utter);
                } catch (e) {}
            };

            try {
                if (pendingSpeakTimer) {
                    clearTimeout(pendingSpeakTimer);
                    pendingSpeakTimer = null;
                }
                const shouldInterrupt = (priority === 'critical' || priority === 'ui' || priority === 'lang') &&
                    (window.speechSynthesis.speaking || window.speechSynthesis.pending);
                if (shouldInterrupt) {
                    window.speechSynthesis.cancel();
                    pendingSpeakTimer = setTimeout(() => {
                        pendingSpeakTimer = null;
                        dispatchUtter();
                    }, 65);
                } else {
                    dispatchUtter();
                }
            } catch (e) {}
        }
        return true;
    }

    function showToast(message, type) {
        const container = $('#toast-container');
        if (!container) return;
        const toast = document.createElement('div');
        toast.className = `toast toast-${type || 'info'}`;
        toast.innerHTML = `<span class="toast-msg">${message}</span>`;
        container.appendChild(toast);
        setTimeout(() => {
            toast.classList.add('removing');
            setTimeout(() => toast.remove(), 300);
        }, 3500);
    }

    // ============================================================
    // 4. LANGUAGE SELECTION GATE (Volume Up/Down + 2s Power Hold)
    // ============================================================

    function renderLanguageSelectionUI() {
        const panel = $('#vr-lang-panel');
        const pill = $('#vr-lang-status-pill');
        const topBtn = $('#btn-vr-lang-mode');
        const holdPowerSub = $('#vr-power-sub');
        const volUpSub = $('#vr-volup-sub');
        const volDownSub = $('#vr-voldown-sub');
        const langHint = $('#vr-lang-instruction');

        $$('.vr-lang-option').forEach(btn => {
            const idx = parseInt(btn.dataset.langIdx, 10);
            const active = idx === selectedLangIdx;
            btn.classList.toggle('active', active);
            btn.setAttribute('aria-checked', String(active));
        });

        const cfg = getActiveLangConfig();
        if (panel) panel.classList.toggle('confirmed', languageConfirmed);

        if (!languageConfirmed) {
            if (pill) pill.textContent = `Highlighted: ${cfg.label}`;
            if (topBtn) topBtn.textContent = `🌐 Selecting: ${cfg.label}`;
            if (holdPowerSub) holdPowerSub.textContent = `Confirm "${cfg.label}"`;
            if (volUpSub) volUpSub.textContent = 'Previous Language (Tap/Press)';
            if (volDownSub) volDownSub.textContent = 'Next Language (Tap/Press)';
            if (langHint) langHint.innerHTML = `Selected choice: <strong>${cfg.label}</strong>. Press <strong>Volume Up / Down</strong> to switch, then hold <strong>Power for 2 seconds</strong> to confirm.`;
        } else {
            if (pill) pill.textContent = `Confirmed: ${cfg.label}`;
            if (topBtn) topBtn.textContent = `🌐 ${cfg.label} (Change)`;
            if (holdPowerSub) holdPowerSub.textContent = cameraActive ? 'Hold 2s to Stop Live Camera' : 'Start / Stop Live Camera';
            if (volUpSub) volUpSub.textContent = 'Hold 2s: Start Navigation';
            if (volDownSub) volDownSub.textContent = 'Hold 2s: Stop Navigation';
            if (langHint) langHint.innerHTML = `Active voice &amp; warning language: <strong>${cfg.label}</strong>. Tap above anytime to re-select.`;
        }
    }

    function cycleLanguage(delta) {
        if (languageConfirmed) return;
        selectedLangIdx = (selectedLangIdx + delta + LANGUAGES.length) % LANGUAGES.length;
        const cfg = getActiveLangConfig();
        renderLanguageSelectionUI();
        setStatusBanner('LANGUAGE', `Selected option: ${cfg.label}. Hold Power 2s to confirm.`, 'ready');
        speak(I18N[cfg.code].previewVoice, {
            priority: 'lang',
            langOverride: cfg.code,
        });
    }

    function confirmSelectedLanguage() {
        const cfg = getActiveLangConfig();
        activeLang = cfg.code;
        languageConfirmed = true;
        if (window.AccessRouteI18n) {
            window.AccessRouteI18n.setLang(activeLang);
            window.AccessRouteI18n.applyDomTranslations(document, activeLang);
        }
        resetWarningLatch();
        renderLanguageSelectionUI();
        refreshMapIfVisible();
        renderAgeGroupUI();
        const msg = I18N[activeLang].confirmedMessage + tAgeNavSuffix();
        setStatusBanner('READY', msg, 'ready');
        speak(msg, { priority: 'nav', rememberInstruction: true, langOverride: activeLang });
        // Refresh route steps text in newly chosen language if a route existed
        if (currentRoute) renderRouteSteps();
    }

    function renderAgeGroupUI() {
        const lang = languageConfirmed ? activeLang : 'en';
        const tuning = getAgeVoiceTuning(lang, 'nav');
        const labelMap = AGE_GROUP_LABELS[lang] || AGE_GROUP_LABELS.en;
        $$('.vr-age-option').forEach(btn => {
            const isSel = btn.dataset.ageGroup === activeAgeGroup;
            btn.classList.toggle('active', isSel);
            btn.setAttribute('aria-checked', String(isSel));
        });
        const pill = $('#vr-age-status-pill');
        if (pill) pill.textContent = `${labelMap[activeAgeGroup] || activeAgeGroup} · ${tuning.rate}x`;
        const hint = $('#vr-age-instruction');
        if (hint && window.AccessRouteI18n) {
            const hKey = activeAgeGroup === 'children' ? 'ageHintChildren' : (activeAgeGroup === 'old' ? 'ageHintOld' : 'ageHintElder');
            hint.textContent = window.AccessRouteI18n.t(hKey, lang);
        }
    }

    function setVoiceAgeGroup(group, speakPreview = true) {
        if (!AGE_GROUPS.includes(group)) group = 'elder';
        activeAgeGroup = group;
        if (window.AccessRouteI18n && window.AccessRouteI18n.setAgeGroup) {
            window.AccessRouteI18n.setAgeGroup(group);
        }
        resetWarningLatch();
        renderAgeGroupUI();
        if (speakPreview) {
            const previewLang = languageConfirmed ? activeLang : getActiveLangConfig().code;
            const previewText = (AGE_VOICE_PREVIEW[group] && AGE_VOICE_PREVIEW[group][previewLang]) || AGE_VOICE_PREVIEW.elder.en;
            speak(previewText, { priority: 'ui', langOverride: previewLang, forceSpeak: true });
        }
    }

    function cycleAgeGroup() {
        const nextIdx = (AGE_GROUPS.indexOf(activeAgeGroup) + 1) % AGE_GROUPS.length;
        setVoiceAgeGroup(AGE_GROUPS[nextIdx], true);
    }

    function enterLanguageSelection(speakPrompt = true) {
        if (navActive) {
            navActive = false;
            currentRoute = null;
        }
        languageConfirmed = false;
        renderLanguageSelectionUI();
        const promptText = 'Select the language. English, Hindi, Telugu.';
        setStatusBanner('LANGUAGE', `${promptText} Press Volume Up/Down, then hold Power for 2 seconds.`, 'ready');
        if (speakPrompt) {
            speak(`${promptText} ${I18N.en.reopenLangPrompt.replace('Select the language. English, Hindi, Telugu. ', '')}`, {
                priority: 'nav',
                rememberInstruction: true,
                langOverride: 'en',
            });
        }
    }

    // ============================================================
    // 5. CAMPUS SYNC & NAVIGATION LOGIC
    // ============================================================

    function computeSig() {
        return Array.from(activeBarriers.entries())
            .sort((a, b) => a[0].localeCompare(b[0]))
            .map(([k, v]) => `${k}:${v.reason}`)
            .join('|') + `|vh:${VERIFIED_HAZARDS.length}|mem:${blindMemory.reports.length}`;
    }

    function applyBlindCampusSnapshot(data) {
        const nodesMap = data.nodesMap || (() => {
            const m = {};
            (data.nodes || []).forEach(n => { m[n.id] = n; });
            return m;
        })();
        const payload = { nodesMap, ...data };
        dualMaps = data.dualMaps || Shared.createDualCampusMaps(payload);
        window.AccessRouteDualMaps = dualMaps;

        // Blind Navigation uses the second copy of the campus map in memory (`blindMap`)
        NODES = dualMaps.blindMap.nodes;
        EDGES = dualMaps.blindMap.edges;
        VERIFIED_HAZARDS = data.verifiedHazards || [];

        activeBarriers.clear();
        dualMaps.blindMap.barriers.forEach((b, k) => activeBarriers.set(k, b));

        const serverMemObs = data.blindMemoryObservations || [];
        if (data.backendOnline) {
            blindMemory = Shared.buildBlindMemoryFromObservations(serverMemObs, blindMemory);
        } else if (data.blindMemory) {
            blindMemory = data.blindMemory;
        } else {
            blindMemory = Shared.readBlindMemory();
        }
        Shared.writeBlindMemory(blindMemory);
        window.AccessRouteBlindMemory = blindMemory;
        refreshMapIfVisible();
    }

    async function syncCampus(announce = false) {
        const prevSig = lastBarrierSig;
        const data = await Shared.loadCampusData();
        backendOnline = data.backendOnline;
        applyBlindCampusSnapshot(data);

        const badge = $('#vr-backend-badge');
        if (badge) {
            badge.textContent = backendOnline ? '🟢 SQLite + Python CV Online' : '🟡 Offline Local Mode';
            badge.className = `vr-engine-pill ${backendOnline ? 'online' : 'offline'}`;
        }

        const newSig = computeSig();
        lastBarrierSig = newSig;

        if (announce && prevSig && prevSig !== newSig) {
            if (navActive) {
                speak(I18N[activeLang].adminResync, { priority: 'critical', cooldownKey: 'admin-resync' });
                await computeAndApplyRoute(true);
            } else {
                refreshMapIfVisible();
            }
        }
    }

    function populateCampusControls() {
        const srcSel = $('#vr-source');
        const dstSel = $('#vr-destination');
        const scanSegSel = $('#vr-scan-segment');
        const prevSrc = srcSel.value;
        const prevDst = dstSel.value;

        const floors = { 0: [], 1: [] };
        for (const [, node] of Object.entries(NODES)) {
            if (node.type !== 'junction') floors[node.floor].push(node);
        }
        for (const select of [srcSel, dstSel]) {
            select.innerHTML = '';
            for (const [floor, nodes] of Object.entries(floors)) {
                const grp = document.createElement('optgroup');
                grp.label = floor === '0' ? '— Ground Floor —' : '— First Floor —';
                nodes.forEach(n => {
                    const opt = document.createElement('option');
                    opt.value = n.id;
                    opt.textContent = `${n.emoji || ''} ${n.name}`.trim();
                    grp.appendChild(opt);
                });
                select.appendChild(grp);
            }
        }
        srcSel.value = prevSrc && NODES[prevSrc] ? prevSrc : 'main-gate';
        dstSel.value = prevDst && NODES[prevDst] ? prevDst : 'library';

        if (scanSegSel) {
            const prevSeg = scanSegSel.value;
            scanSegSel.innerHTML = '<option value="">Unknown / General Campus Location</option>';
            EDGES.forEach(e => {
                const nF = NODES[e.from], nT = NODES[e.to];
                const opt = document.createElement('option');
                opt.value = e.id;
                opt.textContent = `${e.id}: ${nF ? nF.name : e.from} ↔ ${nT ? nT.name : e.to} (${e.label})`;
                scanSegSel.appendChild(opt);
            });
            if (prevSeg) scanSegSel.value = prevSeg;
        }
        updateLocationDisplay();
    }

    function getActiveSegment() {
        if (currentRoute && currentRoute.edges && currentRoute.edges[currentStepIdx]) {
            return currentRoute.edges[currentStepIdx];
        }
        return null;
    }

    function updateLocationDisplay() {
        const locId = $('#vr-source').value;
        const node = NODES[locId];
        const seg = getActiveSegment();
        $('#vr-loc-text').textContent = node ? `${tNode(locId)} (F${node.floor})` : 'Unknown';
        $('#vr-seg-text').textContent = seg ? `${seg.id} · ${tEdgeLabel(seg)}` : 'Standby';
    }

    function setStatusBanner(statePill, headline, variant = 'ready') {
        const banner = $('#vr-status-banner');
        banner.className = `vr-status-main state-${variant}`;
        $('#vr-nav-state-pill').textContent = statePill;
        $('#vr-status-headline').textContent = headline;
        updateLocationDisplay();
    }

    async function findRouteAsync(source, destination, avoidSegments = []) {
        const preferStepFree = $('#vr-prefer-step-free').checked;
        if (backendOnline) {
            try {
                const params = new URLSearchParams({
                    source,
                    destination,
                    mode: 'blind',
                    stepFree: preferStepFree ? 'true' : 'false',
                    maxSlope: '65',
                    minWidth: '70',
                    avoid: avoidSegments.join(','),
                });
                const res = await Shared.apiRequest(`/api/route?${params.toString()}`);
                return res.found ? { path: res.path, edges: res.edges, totalDistance: res.totalDistance } : null;
            } catch (e) {}
        }
        return Shared.dijkstraRoute(NODES, EDGES, activeBarriers, source, destination, {
            mode: 'blind',
            stepFree: preferStepFree,
            maxSlope: preferStepFree ? 12 : 65,
            minWidth: 70,
            avoidSegments,
        });
    }

    function buildStepGuidance(edge, nextNodeId) {
        const L = I18N[activeLang];
        return L.stepInstruction(tEdgeLabel(edge), edge.distance, tNode(nextNodeId));
    }

    function collectRouteHazardBriefing(route) {
        const L = I18N[activeLang];
        const notices = [];
        route.edges.forEach(e => {
            if (e.type === 'stairs') notices.push(L.stairsCaution.trim());
            else if (e.width <= 80) notices.push(L.tightDoor(e.width).trim());
            const verifiedOnEdge = VERIFIED_HAZARDS.filter(h => h.route_segment_id === e.id);
            verifiedOnEdge.forEach(h => {
                notices.push(L.verifiedAdvisory(tHazardVoice(h.obstacle_type, false)).trim());
            });
        });
        return notices;
    }

    async function computeAndApplyRoute(silentIfNotNavigating = false) {
        const L = I18N[activeLang];
        const source = $('#vr-source').value;
        const dest = $('#vr-destination').value;
        if (!source || !dest) return;

        if (source === dest) {
            currentRoute = null;
            const msg = L.alreadyArrived(tNode(dest));
            setStatusBanner('ARRIVED', msg, 'success');
            $('#vr-route-summary').innerHTML = `<div class="route-summary route-found"><h4>✅ ${msg}</h4></div>`;
            $('#vr-route-steps').innerHTML = '';
            speak(msg, { priority: 'nav', rememberInstruction: true });
            refreshMapIfVisible();
            return;
        }

        const route = await findRouteAsync(source, dest);
        currentRoute = route;
        currentStepIdx = 0;
        refreshMapIfVisible();

        if (!route) {
            navActive = false;
            const msg = L.noSafeRoute(tNode(dest));
            setStatusBanner('BLOCKED', msg, 'danger');
            $('#vr-route-summary').innerHTML = `
                <div class="route-summary route-not-found">
                    <h4>🚫 ${tNode(dest)}</h4>
                    <p>${msg}</p>
                </div>`;
            $('#vr-route-steps').innerHTML = '';
            if (!silentIfNotNavigating) {
                speak(msg, { priority: 'critical', rememberInstruction: true });
            }
            return;
        }

        const hazardNotes = collectRouteHazardBriefing(route);
        const estMin = Math.max(1, Math.ceil(route.totalDistance / 48));

        $('#vr-route-summary').innerHTML = `
            <div class="route-summary route-found">
                <h4>✅ ${tNode(dest)} (${route.totalDistance} m · ~${estMin} min)</h4>
                <p>${L.startedNav}</p>
            </div>
            ${hazardNotes.length ? `<div class="route-summary route-warning"><h4>⚠️ Advisories</h4>${hazardNotes.map(n => `<p>• ${n}</p>`).join('')}</div>` : ''}
        `;

        renderRouteSteps();
        announceCurrentStep(true);
    }

    function renderRouteSteps() {
        const ol = $('#vr-route-steps');
        if (!currentRoute) {
            ol.innerHTML = '';
            return;
        }
        ol.innerHTML = currentRoute.edges.map((edge, idx) => {
            const fromId = currentRoute.path[idx];
            const toId = currentRoute.path[idx + 1];
            const activeCls = idx === currentStepIdx ? 'vr-step-active' : (idx < currentStepIdx ? 'vr-step-done' : '');
            const guide = buildStepGuidance(edge, toId);
            return `
                <li class="route-step ${activeCls}">
                    <span class="step-icon ${idx === currentStepIdx ? 'step-start' : ''}">${idx + 1}</span>
                    <div>
                        <div class="step-text"><strong>${tNode(fromId)} → ${tNode(toId)}</strong> (${edge.distance} m)</div>
                        <div class="step-meta">${guide}</div>
                    </div>
                </li>`;
        }).join('');
    }

    function announceCurrentStep(isInitial = false) {
        if (!currentRoute || !currentRoute.edges[currentStepIdx]) return;
        const L = I18N[activeLang];
        const edge = currentRoute.edges[currentStepIdx];
        const nextNodeId = currentRoute.path[currentStepIdx + 1];
        const destId = $('#vr-destination').value;

        let advanceWarn = '';
        if (edge.type === 'stairs') advanceWarn = L.stairsCaution;
        else if (edge.width <= 80) advanceWarn = L.tightDoor(edge.width);

        const verifiedOnSeg = VERIFIED_HAZARDS.filter(h => h.route_segment_id === edge.id);
        if (verifiedOnSeg.length) {
            advanceWarn += L.verifiedAdvisory(tHazardVoice(verifiedOnSeg[0].obstacle_type, false));
        }

        const guide = buildStepGuidance(edge, nextNodeId);
        const prefix = isInitial
            ? L.startNavPrefix(tNode(destId), currentRoute.totalDistance)
            : L.stepPrefix(currentStepIdx + 1, currentRoute.edges.length);

        const fullMsg = prefix + guide + advanceWarn;
        setStatusBanner('NAVIGATING', guide + advanceWarn, 'nav');
        speak(fullMsg, { priority: 'nav', rememberInstruction: true });
        renderRouteSteps();
    }

    async function startNavigation() {
        if (!languageConfirmed) {
            speak(I18N[getActiveLangConfig().code].confirmLangFirst, { priority: 'ui', langOverride: getActiveLangConfig().code });
            return;
        }
        resetWarningLatch();
        navActive = true;
        await computeAndApplyRoute(false);
    }

    function stopNavigation() {
        if (!languageConfirmed) {
            speak(I18N[getActiveLangConfig().code].confirmLangFirst, { priority: 'ui', langOverride: getActiveLangConfig().code });
            return;
        }
        resetWarningLatch();
        navActive = false;
        currentRoute = null;
        currentStepIdx = 0;
        $('#vr-route-steps').innerHTML = '';
        $('#vr-route-summary').innerHTML = I18N[activeLang].stoppedNav;
        setStatusBanner('STOPPED', I18N[activeLang].stoppedNav, 'ready');
        speak(I18N[activeLang].stoppedNav, { priority: 'ui', rememberInstruction: true });
        refreshMapIfVisible();
    }

    function advanceNextStep() {
        const L = I18N[activeLang];
        if (!languageConfirmed) {
            speak(I18N[getActiveLangConfig().code].confirmLangFirst, { priority: 'ui', langOverride: getActiveLangConfig().code });
            return;
        }
        if (!navActive || !currentRoute) {
            speak(L.startNavBeforeStep, { priority: 'ui' });
            return;
        }
        if (currentStepIdx + 1 >= currentRoute.edges.length) {
            const destId = $('#vr-destination').value;
            $('#vr-source').value = destId;
            navActive = false;
            currentRoute = null;
            const msg = L.arrivedComplete(tNode(destId));
            setStatusBanner('ARRIVED', msg, 'success');
            speak(msg, { priority: 'nav', rememberInstruction: true });
            refreshMapIfVisible();
            return;
        }
        currentStepIdx += 1;
        resetWarningLatch();
        $('#vr-source').value = currentRoute.path[currentStepIdx];
        announceCurrentStep(false);
        refreshMapIfVisible();
    }

    // ============================================================
    // 6. CAMERA, AI OBSTACLE DETECTION & TEST SCENE SIMULATOR
    // ============================================================

    async function tryLoadCocoSsd() {
        if (cocoState !== 'not-loaded') return;
        cocoState = 'loading';
        const pill = $('#vr-cv-model-pill');
        pill.textContent = 'Loading TF.js Model...';

        const loadScript = src => new Promise((resolve, reject) => {
            const s = document.createElement('script');
            s.src = src;
            s.async = true;
            const timer = setTimeout(() => reject(new Error('Script load timeout')), 5500);
            s.onload = () => { clearTimeout(timer); resolve(); };
            s.onerror = () => { clearTimeout(timer); reject(new Error('Script load blocked/offline')); };
            document.head.appendChild(s);
        });

        try {
            if (!window.tf) await loadScript('https://cdn.jsdelivr.net/npm/@tensorflow/tfjs@4.20.0/dist/tf.min.js');
            if (!window.cocoSsd) await loadScript('https://cdn.jsdelivr.net/npm/@tensorflow-models/coco-ssd@2.2.3/dist/coco-ssd.min.js');
            cocoModel = await window.cocoSsd.load({ base: 'lite_mobilenet_v2' });
            cocoState = 'ready';
            pill.textContent = 'AI Ready: COCO-SSD + Python CV';
        } catch (e) {
            cocoState = 'unavailable';
            pill.textContent = backendOnline ? 'AI Ready: Python SciPy/NumPy CV' : 'Offline Client CV Fallback';
        }
    }

    function getUserMediaCompat(constraints) {
        if (navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === 'function') {
            return navigator.mediaDevices.getUserMedia(constraints);
        }
        const legacyGetUserMedia = navigator.getUserMedia || navigator.webkitGetUserMedia || navigator.mozGetUserMedia;
        if (legacyGetUserMedia) {
            return new Promise((resolve, reject) => legacyGetUserMedia.call(navigator, constraints, resolve, reject));
        }
        return null;
    }

    async function requestCameraStreamWithFallback() {
        const attempts = [
            { video: { facingMode: { ideal: 'environment' }, width: { ideal: 640 }, height: { ideal: 480 } }, audio: false },
            { video: { facingMode: 'environment' }, audio: false },
            { video: true, audio: false },
        ];
        let lastErr = null;
        for (const constraints of attempts) {
            try {
                const promise = getUserMediaCompat(constraints);
                if (!promise) {
                    const missing = new Error('navigator.mediaDevices unavailable');
                    missing.name = 'MediaDevicesUnavailable';
                    throw missing;
                }
                return await promise;
            } catch (err) {
                lastErr = err;
                const name = (err && err.name) || '';
                if (name === 'NotAllowedError' || name === 'PermissionDeniedError' || name === 'SecurityError' || name === 'MediaDevicesUnavailable') {
                    throw err;
                }
                if (name === 'NotReadableError' || name === 'TrackStartError') {
                    // Mobile rear camera may still be releasing right after scanning a QR code; brief wait before fallback.
                    await new Promise(r => setTimeout(r, 450));
                }
            }
        }
        throw lastErr || new Error('Camera unavailable');
    }

    function showCameraErrorWithActions(errBox, messageText, diagLabel) {
        errBox.textContent = '';
        const msgEl = document.createElement('div');
        msgEl.textContent = diagLabel ? `${messageText} (${diagLabel})` : messageText;
        errBox.appendChild(msgEl);

        const actions = document.createElement('div');
        actions.className = 'vr-cam-err-actions';

        const snapLabel = document.createElement('label');
        snapLabel.setAttribute('for', 'vr-photo-input');
        snapLabel.className = 'vr-cam-err-btn';
        snapLabel.textContent = '📸 Open Phone Camera (Take Photo)';

        const retryBtn = document.createElement('button');
        retryBtn.type = 'button';
        retryBtn.className = 'vr-cam-err-btn secondary';
        retryBtn.textContent = '🔄 Retry Live Camera';
        retryBtn.addEventListener('click', () => startCamera());

        actions.appendChild(snapLabel);
        actions.appendChild(retryBtn);
        errBox.appendChild(actions);
        errBox.classList.remove('hidden');
    }

    function classifyCameraFailure(L, err) {
        const name = (err && err.name) || '';
        const secure = typeof window !== 'undefined' ? window.isSecureContext : true;
        if (!secure && (!navigator.mediaDevices || name === 'MediaDevicesUnavailable' || name === 'SecurityError')) {
            return {
                message: L.cameraNeedsHttps || L.cameraUnavailable,
                diag: `HTTP origin: ${window.location.origin} — Open your HTTPS Vercel URL in Chrome/Safari for live video, or tap Open Phone Camera`,
            };
        }
        if (name === 'MediaDevicesUnavailable') {
            return { message: L.cameraInAppBrowser || L.cameraUnavailable, diag: 'WebView / MediaDevices disabled' };
        }
        if (name === 'NotAllowedError' || name === 'PermissionDeniedError' || name === 'SecurityError') {
            return { message: L.cameraDenied, diag: name };
        }
        if (name === 'NotReadableError' || name === 'TrackStartError') {
            return { message: L.cameraBusy || L.cameraUnavailable, diag: name };
        }
        if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
            return { message: L.cameraNotFound || L.cameraUnavailable, diag: name };
        }
        return { message: L.cameraUnavailable, diag: name || (err && err.message) || '' };
    }

    async function startCamera() {
        if (!languageConfirmed) {
            speak(I18N[getActiveLangConfig().code].confirmLangFirst, { priority: 'ui', langOverride: getActiveLangConfig().code });
            return;
        }
        if (cameraActive) {
            stopCamera();
            return;
        }
        const L = I18N[activeLang];
        const errBox = $('#vr-camera-error');
        errBox.classList.add('hidden');
        tryLoadCocoSsd();

        try {
            mediaStream = await requestCameraStreamWithFallback();
            const video = $('#vr-video');
            video.muted = true;
            video.setAttribute('muted', '');
            video.playsInline = true;
            video.setAttribute('playsinline', '');
            video.setAttribute('webkit-playsinline', '');
            video.classList.remove('hidden');
            video.srcObject = mediaStream;
            try {
                await video.play();
            } catch (playErr) {
                if (!mediaStream || !mediaStream.getVideoTracks().length) throw playErr;
            }
            cameraActive = true;
            simModeActive = false;
            $('#vr-sim-watermark').classList.add('hidden');
            $('#vr-viewport-placeholder').classList.add('hidden');
            $('#btn-vr-camera').setAttribute('aria-pressed', 'true');
            $('#btn-vr-camera').classList.add('active');
            $('#vr-camera-btn-label').textContent = 'Stop Camera';
            resetWarningLatch();
            renderLanguageSelectionUI();
            speak(L.cameraEnabled, { priority: 'ui' });

            if (cvInterval) clearInterval(cvInterval);
            cvInterval = setInterval(() => {
                if (!cameraActive || video.readyState < 2) return;
                frameBufferCtx.drawImage(video, 0, 0, frameBufferCanvas.width, frameBufferCanvas.height);
                analyzeCurrentBufferFrame(false);
            }, 1000);
            requestAnimationFrame(drawLiveVideoFrameLoop);
        } catch (err) {
            if (mediaStream) {
                mediaStream.getTracks().forEach(t => t.stop());
                mediaStream = null;
            }
            const video = $('#vr-video');
            if (video) {
                video.srcObject = null;
                video.classList.add('hidden');
            }
            const { message, diag } = classifyCameraFailure(L, err);
            showCameraErrorWithActions(errBox, message, diag);
            speak(message, { priority: 'ui' });
        }
    }

    function stopCamera() {
        cameraActive = false;
        if (cvInterval) { clearInterval(cvInterval); cvInterval = null; }
        if (mediaStream) {
            mediaStream.getTracks().forEach(t => t.stop());
            mediaStream = null;
        }
        const video = $('#vr-video');
        video.srcObject = null;
        video.classList.add('hidden');
        $('#btn-vr-camera').setAttribute('aria-pressed', 'false');
        $('#btn-vr-camera').classList.remove('active');
        $('#vr-camera-btn-label').textContent = 'Start Camera';
        if (!simModeActive) $('#vr-viewport-placeholder').classList.remove('hidden');
        renderLanguageSelectionUI();
        speak(I18N[activeLang].cameraStopped, { priority: 'ui' });
    }

    function drawLiveVideoFrameLoop() {
        if (!cameraActive) return;
        const video = $('#vr-video');
        if (video.readyState >= 2) {
            const canvas = $('#vr-canvas');
            const ctx = canvas.getContext('2d');
            ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
            drawWalkingPathCorridor(ctx, canvas.width, canvas.height);
        }
        requestAnimationFrame(drawLiveVideoFrameLoop);
    }

    function drawWalkingPathCorridor(ctx, w, h) {
        ctx.save();
        ctx.strokeStyle = 'rgba(34, 197, 94, 0.72)';
        ctx.lineWidth = 2;
        ctx.setLineDash([7, 5]);
        ctx.beginPath();
        ctx.moveTo(w * 0.18, h * 0.98);
        ctx.lineTo(w * 0.30, h * 0.42);
        ctx.lineTo(w * 0.70, h * 0.42);
        ctx.lineTo(w * 0.82, h * 0.98);
        ctx.closePath();
        ctx.stroke();
        ctx.fillStyle = 'rgba(15, 23, 42, 0.65)';
        ctx.fillRect(w * 0.31, h * 0.42 - 18, 125, 16);
        ctx.fillStyle = '#86EFAC';
        ctx.font = 'bold 10px sans-serif';
        ctx.fillText('WALKING PATH ZONE', w * 0.32, h * 0.42 - 6);
        ctx.restore();
    }

    function drawDetectionsOverlay(detections) {
        const canvas = $('#vr-canvas');
        const ctx = canvas.getContext('2d');
        const w = canvas.width, h = canvas.height;
        ctx.drawImage(frameBufferCanvas, 0, 0, w, h);
        drawWalkingPathCorridor(ctx, w, h);

        (detections || []).forEach(d => {
            const [bx, by, bw, bh] = d.bbox || [0.25, 0.4, 0.5, 0.3];
            const px = bx * w, py = by * h, pw = bw * w, ph = bh * h;
            const color = d.uncertain ? '#EA580C' : (d.in_walking_path ? '#DC2626' : '#2563EB');

            ctx.save();
            ctx.strokeStyle = color;
            ctx.lineWidth = 3;
            ctx.strokeRect(px, py, pw, ph);

            const tag = `${d.label} ${Math.round(d.confidence * 100)}%${d.in_walking_path ? ' [IN PATH]' : ''}`;
            ctx.font = 'bold 11px sans-serif';
            const tw = Math.min(w - 10, ctx.measureText(tag).width + 12);
            const ty = py > 22 ? py - 20 : py + 4;
            ctx.fillStyle = color;
            ctx.fillRect(px, ty, tw, 18);
            ctx.fillStyle = '#FFFFFF';
            ctx.fillText(tag, px + 6, ty + 13);
            ctx.restore();
        });
    }

    async function runCocoOnCanvas() {
        if (!cocoModel || cocoState !== 'ready') return [];
        try {
            const preds = await cocoModel.detect(frameBufferCanvas);
            const W = frameBufferCanvas.width, H = frameBufferCanvas.height;
            return preds.map(p => ({
                class: p.class,
                score: p.score,
                bbox: [p.bbox[0] / W, p.bbox[1] / H, p.bbox[2] / W, p.bbox[3] / H],
            }));
        } catch (e) {
            return [];
        }
    }

    function analyzeBufferOfflineFallback(isSimulated) {
        const W = frameBufferCanvas.width, H = frameBufferCanvas.height;
        const img = frameBufferCtx.getImageData(0, 0, W, H).data;
        let sumLuma = 0, orangePx = 0, brightFloorPx = 0, darkHolePx = 0, rockPx = 0;

        for (let y = 0; y < H; y += 2) {
            for (let x = 0; x < W; x += 2) {
                const i = (y * W + x) * 4;
                const r = img[i], g = img[i + 1], b = img[i + 2];
                const luma = 0.299 * r + 0.587 * g + 0.114 * b;
                sumLuma += luma;
                if (y > H * 0.48 && x > W * 0.20 && x < W * 0.80) {
                    const maxC = Math.max(r, g, b), minC = Math.min(r, g, b);
                    const sat = maxC > 0 ? (maxC - minC) / maxC : 0;
                    if (r > 180 && g > 70 && g < 165 && b < 75) orangePx++;
                    if (luma > 235 && sat < 0.20) brightFloorPx++;
                    if (luma < 36) darkHolePx++;
                    if (sat < 0.35 && luma >= 45 && luma <= 122) rockPx++;
                }
            }
        }
        const nSamples = (W / 2) * (H / 2);
        const meanLuma = sumLuma / nSamples;
        const detections = [];
        if (meanLuma < 22) {
            return {
                status: 'unclear',
                engine: 'Offline Client Fallback' + (isSimulated ? ' [SIMULATED]' : ''),
                processingMs: 12,
                meanBrightness: Math.round(meanLuma),
                pathClear: false,
                unclearPath: true,
                adminReported: false,
                warnOnly: true,
                detections: [],
                primaryWarning: {
                    category: 'blocked-pathway',
                    urgency: 'critical',
                    confidence: 0.85,
                    uncertain: true,
                    warn_only: true,
                },
                environmentalChanges: [],
            };
        }
        if (orangePx > 1200) {
            detections.push({ category: 'construction', label: 'Construction Barrier (Offline Heuristic)', confidence: 0.68, bbox: [0.32, 0.52, 0.36, 0.36], in_walking_path: true, urgency: 'critical', uncertain: false, proximity: 'near_path', approx_distance_m: 1.5, is_nearby: true, avoid_side: 'right', warn_only: true });
        } else if (brightFloorPx > 1400) {
            detections.push({ category: 'water-spill', label: 'Possible Water Spill (Offline Heuristic)', confidence: 0.56, bbox: [0.28, 0.65, 0.44, 0.22], in_walking_path: true, urgency: 'critical', uncertain: true, proximity: 'near_path', approx_distance_m: 1.0, is_nearby: true, avoid_side: 'right', warn_only: false });
        } else if (darkHolePx > 1200) {
            detections.push({ category: 'pit-hole', label: 'Possible Pit / Drop-off (Offline Heuristic)', confidence: 0.52, bbox: [0.34, 0.64, 0.32, 0.22], in_walking_path: true, urgency: 'critical', uncertain: true, proximity: 'near_path', approx_distance_m: 1.0, is_nearby: true, avoid_side: 'right', warn_only: false });
        } else if (rockPx > 900) {
            detections.push({ category: 'rock-debris', label: 'Rock / Stones on Floor (Offline Heuristic)', confidence: 0.58, bbox: [0.36, 0.62, 0.24, 0.24], in_walking_path: true, urgency: 'critical', uncertain: false, proximity: 'near_path', approx_distance_m: 1.0, is_nearby: true, avoid_side: 'right', warn_only: false });
        }
        const topCat = detections.length ? detections[0].category : null;
        const reportable = Boolean(topCat && !isWarnOnlyCategory(topCat));
        return {
            status: detections.length ? 'hazard_detected' : 'clear',
            engine: 'Offline Client Heuristic [PROTOTYPE FALLBACK]',
            processingMs: 14,
            meanBrightness: Math.round(meanLuma),
            pathClear: detections.length === 0,
            unclearPath: false,
            adminReported: reportable,
            warnOnly: Boolean(detections.length && !reportable),
            detections,
            primaryWarning: detections[0] || null,
            environmentalChanges: [],
        };
    }

    async function analyzeCurrentBufferFrame(isSimulated) {
        if (cvInFlight) return;
        cvInFlight = true;
        try {
            const neuralDetections = await runCocoOnCanvas();
            const imageDataUrl = frameBufferCanvas.toDataURL('image/jpeg', 0.80);
            const curNode = NODES[$('#vr-source').value];
            const activeSeg = getActiveSegment();
            const scanSel = $('#vr-scan-segment');
            const segId = activeSeg ? activeSeg.id : (scanSel && scanSel.value ? scanSel.value : null);
            const locText = curNode ? `${curNode.name} (Floor ${curNode.floor})` : 'Campus Pathway';

            let result;
            if (backendOnline) {
                result = await Shared.apiRequest('/api/vision/analyze', {
                    method: 'POST',
                    body: JSON.stringify({
                        imageDataUrl,
                        location: locText,
                        routeSegmentId: segId,
                        neuralDetections,
                        isSimulatedFeed: isSimulated,
                        saveSnapshot: true,
                    }),
                });
                if (result.campus) {
                    applyBlindCampusSnapshot({ backendOnline: true, ...result.campus });
                    lastBarrierSig = computeSig();
                }
            } else {
                result = analyzeBufferOfflineFallback(isSimulated);
                if (result.primaryWarning && !isWarnOnlyCategory(result.primaryWarning.category)) {
                    const pw = result.primaryWarning;
                    const obs = {
                        observation_id: 'OBS-AUTO-' + Date.now(),
                        obstacle_type: pw.category,
                        description: `${isSimulated ? '[SIMULATED TEST] ' : ''}Blind Camera detected ${pw.label} (${Math.round(pw.confidence * 100)}%). Blocking Blind path until resolved/rejected.`,
                        image_reference: imageDataUrl,
                        location: locText,
                        route_segment_id: segId,
                        confidence: pw.confidence,
                        reported_by: 'VisionRoute AI Camera',
                        source: 'AI Detection',
                        nav_mode: 'blind',
                        affects_wheelchair: 0,
                        affects_blind: 1,
                        route_blocked: segId ? 1 : 0,
                        created_at: new Date().toISOString(),
                        verification_status: 'Pending Verification',
                        change_type: 'new_obstacle',
                        deduplicated: false,
                    };
                    const list = Shared.readLocalObservations();
                    list.unshift(obs);
                    Shared.writeLocalObservations(list);
                    blindMemory = Shared.buildBlindMemoryFromObservations(list, blindMemory);
                    Shared.writeBlindMemory(blindMemory);
                    window.AccessRouteBlindMemory = blindMemory;
                    if (segId) {
                        activeBarriers.set(segId, {
                            edgeId: segId,
                            scope: 'blind',
                            reason: pw.category,
                            notes: obs.description,
                            reportedBy: 'VisionRoute AI Camera',
                            source: 'Blind Pending Memory',
                            observationId: obs.observation_id,
                            reportedAt: new Date(),
                            affectsWheelchair: false,
                            affectsBlind: true,
                        });
                        if (dualMaps && dualMaps.blindMap) {
                            dualMaps.blindMap.barriers.set(segId, activeBarriers.get(segId));
                        }
                        Shared.writeLocalBarriers(activeBarriers, 'blind');
                    }
                    result.environmentalChanges = [obs];
                }
            }

            renderVisionResults(result, segId);
        } catch (err) {
            $('#vr-frame-meta').textContent = `Analysis error: ${err.message}`;
        } finally {
            cvInFlight = false;
        }
    }

    async function renderVisionResults(result, activeSegId) {
        drawDetectionsOverlay(result.detections);
        $('#vr-cv-model-pill').textContent = result.engine;
        $('#vr-frame-meta').textContent = `${result.processingMs} ms · Luma ${result.meanBrightness} · ${result.detections.length} detection(s)`;

        const listEl = $('#vr-detections-list');
        if (result.unclearPath) {
            listEl.innerHTML = `<div class="vr-det-item crit"><strong>🌑 Path Unclear / Low Visibility</strong><br><small>Mean brightness: ${result.meanBrightness}. Cannot verify safety.</small></div>`;
        } else if (!result.detections.length) {
            listEl.innerHTML = `<div class="vr-det-item ok"><strong>🟢 Forward Walking Zone Clear</strong><br><small>No above-threshold obstacles observed on camera frame.</small></div>`;
        } else {
            listEl.innerHTML = result.detections.map(d => {
                const distLabel = d.approx_distance_m ? `~${d.approx_distance_m} m` : d.proximity;
                const avoidLabel = (d.avoid_side === 'left' || d.avoid_side === 'right') ? ` · Pass ${d.avoid_side.toUpperCase()} (2 steps)` : '';
                const warnOnlyLabel = isWarnOnlyCategory(d.category) ? ' · Warn-Only (No Admin Report)' : ' · Blind Report & Path Block';
                return `
                <div class="vr-det-item ${d.in_walking_path ? 'crit' : 'side'}">
                    <div style="display:flex; justify-content:space-between;">
                        <strong>${d.label}</strong>
                        <span>${Math.round(d.confidence * 100)}%</span>
                    </div>
                    <small>${d.in_walking_path ? '⚠️ In Path (' + distLabel + avoidLabel + ')' : 'Side Periphery'} · ${d.detector}${warnOnlyLabel}</small>
                </div>`;
            }).join('');
        }

        const chLog = $('#vr-change-log');
        const autoPill = $('#vr-auto-report-pill');
        if (result.primaryWarning && (result.warnOnly || isWarnOnlyCategory(result.primaryWarning.category))) {
            if (autoPill) {
                autoPill.innerHTML = `⚠️ <strong>User Warning Only:</strong> <code>${result.primaryWarning.category}</code> detected (~${result.primaryWarning.approx_distance_m || '?'}m) — warned user directly and <strong>NOT</strong> reported to Admin.`;
            }
        }
        if (result.environmentalChanges && result.environmentalChanges.length) {
            result.environmentalChanges.forEach(c => {
                const badge = c.deduplicated
                    ? `🔁 Auto-Merged Blind Report (x${c.duplicate_count})`
                    : (c.change_type === 'disappeared_obstacle' ? '🔍 Possible Clearance (Unverified)' : `📤 Blind Report Sent & Path Blocked`);
                const row = document.createElement('div');
                row.className = 'vr-det-item change';
                row.innerHTML = `<strong>${badge}</strong><br><small>${c.obstacle_type} at ${c.location} · ID: ${c.observation_id}</small>`;
                chLog.prepend(row);
                while (chLog.children.length > 6) chLog.removeChild(chLog.lastChild);

                if (autoPill && c.change_type !== 'disappeared_obstacle') {
                    autoPill.innerHTML = `📤 <strong>Auto-Reported Blind Hazard:</strong> <code>${c.obstacle_type}</code> at ${c.location} (${c.observation_id} · Blind Path Blocked · Wheelchair Unaffected)`;
                }
            });
        }

        // Strict Selected-Language Audio Warnings + Approximate Distance + Two-Step Side Guidance (Max Once Every Encounter)
        if (result.primaryWarning) {
            const pw = result.primaryWarning;
            const L = I18N[activeLang];
            let localizedBaseWarning = tHazardVoice(pw.category, Boolean(result.unclearPath));

            if (!result.unclearPath && pw.approx_distance_m !== undefined && pw.approx_distance_m !== null) {
                localizedBaseWarning += L.approxDistPrefix(pw.approx_distance_m);
                if (pw.is_nearby && (pw.avoid_side === 'left' || pw.avoid_side === 'right')) {
                    localizedBaseWarning += tStepAside(pw.avoid_side);
                }
            }

            const warnKey = `${activeLang}:${result.unclearPath ? 'unclear' : pw.category}`;
            clearFramesStreak = 0;
            let alertVoice = localizedBaseWarning;
            let statusVariant = 'danger';

            if (!result.unclearPath && !isWarnOnlyCategory(pw.category)) {
                // Persist spoken warning in Blind Navigation memory alongside its report until rejected/resolved
                const matching = (blindMemory.warnings || []).find(w =>
                    w.category === pw.category && (!activeSegId || w.segmentId === activeSegId)
                );
                if (matching) {
                    matching.message = localizedBaseWarning;
                } else if (result.environmentalChanges && result.environmentalChanges.length) {
                    const obs = result.environmentalChanges[0];
                    blindMemory.warnings.unshift({
                        observationId: obs.observation_id,
                        segmentId: activeSegId || obs.route_segment_id || null,
                        category: pw.category,
                        location: obs.location || 'Campus Pathway',
                        status: obs.verification_status || 'Pending Verification',
                        blocked: true,
                        message: localizedBaseWarning,
                        createdAt: obs.created_at || new Date().toISOString(),
                    });
                }
                Shared.writeBlindMemory(blindMemory);
                window.AccessRouteBlindMemory = blindMemory;
            }

            if (navActive && currentRoute && !result.unclearPath && !isWarnOnlyCategory(pw.category)) {
                const seg = getActiveSegment();
                const currentNodeId = currentRoute.path[currentStepIdx];
                const destId = $('#vr-destination').value;
                if (seg && currentNodeId && destId) {
                    const altRoute = await findRouteAsync(currentNodeId, destId, [seg.id]);
                    if (altRoute && altRoute.edges && altRoute.edges.length) {
                        const via = altRoute.edges.map(e => tEdgeLabel(e)).slice(0, 2).join(', ');
                        alertVoice = L.altAvailable(localizedBaseWarning, via);
                        setStatusBanner('STOP & REROUTE', alertVoice, 'warn');
                        statusVariant = 'warn';
                    } else {
                        alertVoice = L.blockedWaitHelp(localizedBaseWarning);
                        setStatusBanner('PATH BLOCKED', alertVoice, 'danger');
                    }
                }
            } else {
                setStatusBanner(result.unclearPath ? 'UNCLEAR VIEW' : 'OBSTACLE AHEAD', alertVoice, statusVariant);
            }

            if (languageConfirmed) {
                speak(alertVoice, { priority: 'critical', cooldownKey: warnKey });
            }
        } else {
            clearFramesStreak += 1;
            if (!simModeActive && clearFramesStreak >= CLEAR_RESET_STREAK) {
                resetWarningLatch();
            }
            if (navActive && currentRoute) {
                const seg = getActiveSegment();
                if (seg) {
                    const nextNodeId = currentRoute.path[currentStepIdx + 1];
                    setStatusBanner('NAVIGATING', buildStepGuidance(seg, nextNodeId), 'nav');
                }
            }
        }
    }

    // ============================================================
    // 7. EXPLICIT PROTOTYPE TEST SCENE GENERATOR
    // ============================================================

    function drawTestScene(sceneKey) {
        if (cameraActive) stopCamera();
        simModeActive = true;
        if (sceneKey === 'clear') resetWarningLatch();
        $('#vr-sim-watermark').classList.remove('hidden');
        $('#vr-viewport-placeholder').classList.add('hidden');

        const W = frameBufferCanvas.width, H = frameBufferCanvas.height;
        const ctx = frameBufferCtx;

        if (sceneKey === 'dark') {
            ctx.fillStyle = '#070709';
            ctx.fillRect(0, 0, W, H);
            ctx.fillStyle = '#111216';
            ctx.fillRect(40, 40, W - 80, H - 80);
            analyzeCurrentBufferFrame(true);
            return;
        }

        ctx.fillStyle = '#D8DEE6';
        ctx.fillRect(0, 0, W, H * 0.45);
        ctx.fillStyle = '#CBD5E1';
        ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(130, H * 0.42); ctx.lineTo(130, H * 0.65); ctx.lineTo(0, H); ctx.closePath(); ctx.fill();
        ctx.beginPath(); ctx.moveTo(W, 0); ctx.lineTo(W - 130, H * 0.42); ctx.lineTo(W - 130, H * 0.65); ctx.lineTo(W, H); ctx.closePath(); ctx.fill();

        ctx.fillStyle = '#94A3B8';
        ctx.fillRect(0, H * 0.45, W, H * 0.55);
        ctx.strokeStyle = '#8292A6';
        ctx.lineWidth = 1;
        for (let y = H * 0.52; y < H; y += 28) {
            ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke();
        }

        if (sceneKey === 'person') {
            ctx.fillStyle = '#1E293B';
            ctx.fillRect(W * 0.36, H * 0.34, W * 0.14, H * 0.44);
            ctx.fillStyle = '#0F172A';
            ctx.fillRect(W * 0.365, H * 0.64, W * 0.055, H * 0.24);
            ctx.fillRect(W * 0.44, H * 0.64, W * 0.055, H * 0.24);
            ctx.fillStyle = '#FDBA74';
            ctx.beginPath(); ctx.arc(W * 0.43, H * 0.27, 22, 0, Math.PI * 2); ctx.fill();
        } else if (sceneKey === 'pole') {
            // Distinct cylindrical pillar slightly left-of-center so right side has open clearance
            ctx.fillStyle = '#1E293B';
            ctx.fillRect(W * 0.40, H * 0.12, W * 0.06, H * 0.74);
            ctx.fillStyle = '#475569';
            ctx.fillRect(W * 0.415, H * 0.12, W * 0.015, H * 0.74);
        } else if (sceneKey === 'construction') {
            ctx.fillStyle = '#F97316';
            ctx.fillRect(W * 0.24, H * 0.52, W * 0.52, H * 0.22);
            ctx.fillStyle = '#FACC15';
            for (let x = W * 0.26; x < W * 0.72; x += 36) ctx.fillRect(x, H * 0.54, 14, H * 0.18);
            ctx.fillStyle = '#EA580C';
            ctx.beginPath(); ctx.moveTo(W * 0.35, H * 0.88); ctx.lineTo(W * 0.40, H * 0.56); ctx.lineTo(W * 0.45, H * 0.88); ctx.fill();
            ctx.beginPath(); ctx.moveTo(W * 0.56, H * 0.88); ctx.lineTo(W * 0.61, H * 0.56); ctx.lineTo(W * 0.66, H * 0.88); ctx.fill();
        } else if (sceneKey === 'stairs') {
            for (let k = 0; k < 8; k++) {
                const yTop = H * 0.36 + k * 24;
                ctx.fillStyle = '#475569';
                ctx.fillRect(W * 0.18, yTop, W * 0.64, 10);
                ctx.fillStyle = '#E2E8F0';
                ctx.fillRect(W * 0.18, yTop + 10, W * 0.64, 14);
            }
        } else if (sceneKey === 'water') {
            ctx.fillStyle = '#7C8B9E';
            ctx.fillRect(0, H * 0.45, W, H * 0.55);
            const grad = ctx.createRadialGradient(W * 0.50, H * 0.74, 12, W * 0.50, H * 0.74, 95);
            grad.addColorStop(0, '#FFFFFF');
            grad.addColorStop(0.55, '#F1F5F9');
            grad.addColorStop(1, '#DCE5EF');
            ctx.fillStyle = grad;
            ctx.beginPath();
            ctx.ellipse(W * 0.50, H * 0.74, 110, 48, 0, 0, Math.PI * 2);
            ctx.fill();
        } else if (sceneKey === 'pit') {
            ctx.fillStyle = '#CBD5E1';
            ctx.fillRect(0, H * 0.45, W, H * 0.55);
            ctx.fillStyle = '#090D16';
            ctx.beginPath();
            ctx.ellipse(W * 0.50, H * 0.74, 85, 42, 0, 0, Math.PI * 2);
            ctx.fill();
        } else if (sceneKey === 'rock') {
            ctx.fillStyle = '#57534E';
            ctx.beginPath();
            ctx.moveTo(W * 0.37, H * 0.82);
            ctx.lineTo(W * 0.39, H * 0.66);
            ctx.lineTo(W * 0.46, H * 0.59);
            ctx.lineTo(W * 0.55, H * 0.63);
            ctx.lineTo(W * 0.59, H * 0.78);
            ctx.lineTo(W * 0.51, H * 0.85);
            ctx.closePath();
            ctx.fill();
            // Faceted planes & rough crevices
            ctx.fillStyle = '#78716C';
            ctx.beginPath();
            ctx.moveTo(W * 0.39, H * 0.66);
            ctx.lineTo(W * 0.46, H * 0.59);
            ctx.lineTo(W * 0.52, H * 0.69);
            ctx.lineTo(W * 0.43, H * 0.72);
            ctx.closePath();
            ctx.fill();
            ctx.fillStyle = '#3F3A36';
            ctx.beginPath();
            ctx.moveTo(W * 0.43, H * 0.72);
            ctx.lineTo(W * 0.52, H * 0.69);
            ctx.lineTo(W * 0.59, H * 0.78);
            ctx.lineTo(W * 0.51, H * 0.85);
            ctx.closePath();
            ctx.fill();
            // Textured ridges
            ctx.fillStyle = '#87807A';
            ctx.fillRect(W * 0.42, H * 0.64, 14, 7);
            ctx.fillRect(W * 0.48, H * 0.74, 16, 6);
            ctx.fillStyle = '#4A4540';
            ctx.fillRect(W * 0.45, H * 0.68, 12, 8);
        } else if (sceneKey === 'bag') {
            ctx.fillStyle = '#1D4ED8';
            ctx.fillRect(W * 0.40, H * 0.64, W * 0.18, H * 0.22);
            ctx.fillStyle = '#F59E0B';
            ctx.fillRect(W * 0.43, H * 0.69, W * 0.12, H * 0.05);
        } else if (sceneKey === 'door') {
            ctx.fillStyle = '#334155';
            ctx.fillRect(W * 0.19, H * 0.12, W * 0.62, H * 0.68);
            ctx.fillStyle = '#D9B99B';
            ctx.fillRect(W * 0.23, H * 0.16, W * 0.54, H * 0.62);
            ctx.fillStyle = '#64748B';
            ctx.fillRect(W * 0.69, H * 0.46, 16, 10);
        }

        analyzeCurrentBufferFrame(true);
    }

    // ============================================================
    // 8. EMERGENCY ASSISTANCE & SPEECH COMMANDS
    // ============================================================

    function notifyManualReportDisabled() {
        const msg = I18N[activeLang].manualReportDisabled;
        speak(msg, { priority: 'ui' });
        showToast(msg, 'info');
    }

    async function triggerEmergencyAssistance() {
        const curNodeId = $('#vr-source').value;
        const curNode = NODES[curNodeId];
        const seg = getActiveSegment();
        const locEnglish = curNode ? `${curNode.name} (Floor ${curNode.floor})` : 'Main Gate';
        const locSpoken = curNode ? tNode(curNodeId) : 'Main Gate';
        const segText = seg ? `${seg.id} (${seg.label})` : 'No active route segment';

        $('#vr-emg-details').innerHTML = `
            <p><strong>Location:</strong> ${locEnglish}</p>
            <p><strong>Route Segment:</strong> ${segText}</p>
            <p><strong>Timestamp:</strong> ${new Date().toLocaleTimeString()}</p>
        `;
        $('#vr-emergency-modal').classList.remove('hidden');

        if (backendOnline) {
            Shared.apiRequest('/api/assistance', {
                method: 'POST',
                body: JSON.stringify({
                    module: 'blind',
                    location: locEnglish,
                    routeSegmentId: seg ? seg.id : null,
                    reason: `Blind user requested assistance in VisionRoute (${activeLang.toUpperCase()}).`,
                }),
            }).catch(() => {});
        }

        speak(I18N[activeLang].emergencyMsg(locSpoken), { priority: 'critical' });
    }

    function startVoiceRecognition(onResultCallback, statusTargetEl) {
        const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
        const L = I18N[activeLang];
        if (!Rec) {
            if (statusTargetEl) statusTargetEl.textContent = L.sttUnavailable;
            speak(L.sttUnavailable, { priority: 'ui' });
            return;
        }
        try {
            const rec = new Rec();
            rec.lang = getActiveLangConfig().speechLang;
            rec.interimResults = false;
            rec.maxAlternatives = 1;
            if (statusTargetEl) statusTargetEl.textContent = '🎙️ ...';
            rec.onresult = ev => {
                const spoken = ev.results[0][0].transcript.trim();
                if (statusTargetEl) statusTargetEl.textContent = `"${spoken}"`;
                onResultCallback(spoken);
            };
            rec.onerror = ev => {
                if (statusTargetEl) statusTargetEl.textContent = `Voice input stopped (${ev.error}).`;
            };
            rec.start();
        } catch (err) {
            if (statusTargetEl) statusTargetEl.textContent = L.sttUnavailable;
        }
    }

    function handleSpokenCommand(transcript) {
        const L = I18N[activeLang];
        const t = transcript.toLowerCase();
        for (const [nid, node] of Object.entries(NODES)) {
            if (node.type === 'junction') continue;
            const localName = tNode(nid).toLowerCase();
            if (t.includes(node.name.toLowerCase()) || t.includes(localName)) {
                $('#vr-destination').value = nid;
                speak(L.destSetCheck(tNode(nid)), { priority: 'nav' });
                if (languageConfirmed) startNavigation();
                return;
            }
        }
        if (t.includes('start navigation') || t.includes('navigate') || t.includes('शुरू') || t.includes('ప్రారంభ')) startNavigation();
        else if (t.includes('stop navigation') || t.includes('stop') || t.includes('रोक') || t.includes('ఆప')) stopNavigation();
        else if (t.includes('start camera') || t.includes('camera on')) startCamera();
        else if (t.includes('stop camera') || t.includes('camera off')) stopCamera();
        else if (t.includes('report')) notifyManualReportDisabled();
        else if (t.includes('help') || t.includes('emergency') || t.includes('मदद') || t.includes('సహాయ')) triggerEmergencyAssistance();
        else if (t.includes('next')) advanceNextStep();
        else if (t.includes('repeat')) speak(lastInstruction, { priority: 'ui' });
        else if (t.includes('voice off') || t.includes('mute')) toggleVoiceGuidance(false);
        else if (t.includes('voice on')) toggleVoiceGuidance(true);
        else speak(L.sttUnmatched(transcript), { priority: 'ui' });
    }

    function toggleVoiceGuidance(explicitVal) {
        const L = I18N[activeLang];
        voiceEnabled = explicitVal !== undefined ? explicitVal : !voiceEnabled;
        const btn = $('#btn-vr-voice-toggle');
        btn.setAttribute('aria-pressed', String(voiceEnabled));
        btn.classList.toggle('active', voiceEnabled);
        btn.textContent = voiceEnabled ? '🔊 Voice: ON' : '🔇 Voice: OFF';
        if (!voiceEnabled && 'speechSynthesis' in window) window.speechSynthesis.cancel();
        speak(voiceEnabled ? L.voiceOn : L.voiceOff, { priority: 'ui', forceSpeak: true });
    }

    function refreshMapIfVisible() {
        const svg = $('#vr-campus-map');
        if (!svg) return;
        Shared.renderCampusSVG(svg, {
            nodesMap: NODES,
            edgesList: EDGES,
            activeBarriersMap: activeBarriers,
            currentRoute,
            sourceId: $('#vr-source').value,
            destId: $('#vr-destination').value,
            activeFloor: 'both',
            verifiedHazards: VERIFIED_HAZARDS,
            lang: languageConfirmed ? activeLang : 'en',
        });
    }

    // ============================================================
    // 9. HARDWARE CONTROLS & INITIALIZATION
    // ============================================================

    function bindPhotoUpload(inputEl, onImageReady) {
        inputEl.addEventListener('change', ev => {
            const file = ev.target.files && ev.target.files[0];
            if (!file) return;
            const reader = new FileReader();
            reader.onload = () => {
                const img = new Image();
                img.onload = () => {
                    onImageReady(img, reader.result);
                    inputEl.value = '';
                };
                img.src = reader.result;
            };
            reader.readAsDataURL(file);
        });
    }

    function initHardwareHoldControls() {
        const feedback = $('#vr-hold-feedback');
        const setHoldStatus = txt => { if (feedback) feedback.textContent = txt; };
        const resetFeedback = () => setHoldStatus(languageConfirmed ? 'Hold 2.0s to Trigger' : 'Tap Vol+/Vol- · Hold Power 2s');

        const isPowerKey = e => (
            e.key === 'Power' ||
            e.key === 'WakeUp' ||
            e.code === 'Power' ||
            e.key === 'F9' ||
            (e.altKey && e.key.toLowerCase() === 'p')
        );
        const isVolUpKey = e => (
            e.key === 'AudioVolumeUp' ||
            e.code === 'AudioVolumeUp' ||
            e.key === 'VolumeUp' ||
            (e.key === 'ArrowUp' && !e.altKey && !e.ctrlKey && !e.metaKey)
        );
        const isVolDownKey = e => (
            e.key === 'AudioVolumeDown' ||
            e.code === 'AudioVolumeDown' ||
            e.key === 'VolumeDown' ||
            (e.key === 'ArrowDown' && !e.altKey && !e.ctrlKey && !e.metaKey)
        );

        // 1. Power Button (Hold 2s) -> Confirm Language OR Toggle Camera
        const powerBtn = $('#btn-vr-power-2s');
        const powerProg = $('#vr-power-progress');
        const onPowerComplete = () => {
            resetFeedback();
            if (!languageConfirmed) {
                confirmSelectedLanguage();
            } else if (cameraActive) {
                stopCamera();
            } else {
                startCamera();
            }
        };
        const onPowerProg = elapsed => setHoldStatus(`Power: ${Math.max(0, (2000 - elapsed) / 1000).toFixed(1)}s`);
        if (powerBtn) {
            Shared.attachHoldGesture(powerBtn, {
                durationMs: 2000,
                progressEl: powerProg,
                onProgress: onPowerProg,
                onCancel: resetFeedback,
                onComplete: onPowerComplete,
            });
        }
        Shared.bindHardwareKeyHold({
            durationMs: 2000,
            progressEl: powerProg,
            matchFn: isPowerKey,
            onProgress: onPowerProg,
            onCancel: resetFeedback,
            onComplete: onPowerComplete,
        });

        // 2. Volume Up -> Quick language switch during selection OR Hold 2s Start Navigation
        const volUpBtn = $('#btn-vr-volup-2s');
        const volUpProg = $('#vr-volup-progress');
        const onVolUpComplete = () => {
            resetFeedback();
            if (languageConfirmed) startNavigation();
        };
        if (volUpBtn) {
            Shared.attachHoldGesture(volUpBtn, {
                durationMs: 2000,
                progressEl: volUpProg,
                onStart: () => { if (!languageConfirmed) cycleLanguage(-1); },
                onProgress: elapsed => { if (languageConfirmed) setHoldStatus(`Vol+: ${Math.max(0, (2000 - elapsed) / 1000).toFixed(1)}s`); },
                onCancel: resetFeedback,
                onComplete: onVolUpComplete,
            });
        }
        Shared.bindHardwareKeyHold({
            durationMs: 2000,
            progressEl: volUpProg,
            matchFn: isVolUpKey,
            onStart: () => { if (!languageConfirmed) cycleLanguage(-1); },
            onProgress: elapsed => { if (languageConfirmed) setHoldStatus(`Vol+: ${Math.max(0, (2000 - elapsed) / 1000).toFixed(1)}s`); },
            onCancel: resetFeedback,
            onComplete: onVolUpComplete,
        });

        // 3. Volume Down -> Quick language switch during selection OR Hold 2s Stop Navigation
        const volDownBtn = $('#btn-vr-voldown-2s');
        const volDownProg = $('#vr-voldown-progress');
        const onVolDownComplete = () => {
            resetFeedback();
            if (languageConfirmed) stopNavigation();
        };
        if (volDownBtn) {
            Shared.attachHoldGesture(volDownBtn, {
                durationMs: 2000,
                progressEl: volDownProg,
                onStart: () => { if (!languageConfirmed) cycleLanguage(1); },
                onProgress: elapsed => { if (languageConfirmed) setHoldStatus(`Vol-: ${Math.max(0, (2000 - elapsed) / 1000).toFixed(1)}s`); },
                onCancel: resetFeedback,
                onComplete: onVolDownComplete,
            });
        }
        Shared.bindHardwareKeyHold({
            durationMs: 2000,
            progressEl: volDownProg,
            matchFn: isVolDownKey,
            onStart: () => { if (!languageConfirmed) cycleLanguage(1); },
            onProgress: elapsed => { if (languageConfirmed) setHoldStatus(`Vol-: ${Math.max(0, (2000 - elapsed) / 1000).toFixed(1)}s`); },
            onCancel: resetFeedback,
            onComplete: onVolDownComplete,
        });
    }

    async function init() {
        if ('speechSynthesis' in window) {
            window.speechSynthesis.getVoices();
            window.speechSynthesis.onvoiceschanged = () => {
                window.speechSynthesis.getVoices();
            };
        }
        await syncCampus(false);
        populateCampusControls();
        refreshMapIfVisible();
        tryLoadCocoSsd();
        initHardwareHoldControls();

        renderAgeGroupUI();
        $$('.vr-age-option').forEach(btn => {
            btn.addEventListener('click', () => setVoiceAgeGroup(btn.dataset.ageGroup, true));
        });
        const agePrevBtn = $('#btn-vr-age-preview');
        if (agePrevBtn) {
            agePrevBtn.addEventListener('click', () => setVoiceAgeGroup(activeAgeGroup, true));
        }
        window.addEventListener('storage', () => {
            if (window.AccessRouteI18n && window.AccessRouteI18n.getAgeGroup) {
                const saved = window.AccessRouteI18n.getAgeGroup();
                if (saved !== activeAgeGroup) {
                    activeAgeGroup = saved;
                    renderAgeGroupUI();
                }
            }
        });

        // Start in Language Selection mode upon opening VisionRoute
        enterLanguageSelection(true);

        // Allow clicking language card visually to highlight option (still confirm via 2s Power hold)
        $$('.vr-lang-option').forEach(btn => {
            btn.addEventListener('click', () => {
                languageConfirmed = false;
                selectedLangIdx = parseInt(btn.dataset.langIdx, 10) || 0;
                const cfg = getActiveLangConfig();
                renderLanguageSelectionUI();
                setStatusBanner('LANGUAGE', `Selected option: ${cfg.label}. Hold Power 2s to confirm.`, 'ready');
                speak(I18N[cfg.code].previewVoice, { priority: 'lang', langOverride: cfg.code });
            });
        });

        $('#btn-vr-lang-mode').addEventListener('click', () => enterLanguageSelection(true));

        $('#btn-vr-voice-toggle').addEventListener('click', () => toggleVoiceGuidance());
        $('#btn-vr-contrast').addEventListener('click', () => {
            const on = document.body.classList.toggle('high-contrast');
            $('#btn-vr-contrast').setAttribute('aria-pressed', String(on));
        });

        $('#vr-source').addEventListener('change', () => {
            updateLocationDisplay();
            if (navActive && languageConfirmed) computeAndApplyRoute(false);
            else refreshMapIfVisible();
        });
        $('#vr-destination').addEventListener('change', () => {
            if (navActive && languageConfirmed) computeAndApplyRoute(false);
            else refreshMapIfVisible();
        });
        $('#vr-prefer-step-free').addEventListener('change', () => {
            if (navActive && languageConfirmed) computeAndApplyRoute(false);
        });

        $$('.vr-chip-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                const d = btn.dataset.dest;
                if (d && NODES[d]) {
                    $('#vr-destination').value = d;
                    speak(I18N[activeLang].selectedDest(tNode(d)), { priority: 'ui' });
                    if (navActive && languageConfirmed) computeAndApplyRoute(false);
                    else refreshMapIfVisible();
                }
            });
        });

        $('#btn-vr-mic').addEventListener('click', () => {
            startVoiceRecognition(handleSpokenCommand, $('#vr-mic-status'));
        });

        $('#btn-vr-start').addEventListener('click', startNavigation);
        $('#btn-vr-stop').addEventListener('click', stopNavigation);
        $('#btn-vr-camera').addEventListener('click', startCamera);
        $('#btn-vr-repeat').addEventListener('click', () => speak(lastInstruction, { priority: 'ui' }));
        $('#btn-vr-next-step').addEventListener('click', advanceNextStep);
        $('#btn-vr-emergency').addEventListener('click', triggerEmergencyAssistance);
        $('#btn-vr-emg-close').addEventListener('click', () => $('#vr-emergency-modal').classList.add('hidden'));

        $('#btn-vr-analyze-once').addEventListener('click', () => {
            if (!cameraActive && !simModeActive) {
                showToast('Capture a photo, start camera, or click a Test Scene first.', 'info');
                return;
            }
            analyzeCurrentBufferFrame(simModeActive);
        });

        bindPhotoUpload($('#vr-photo-input'), img => {
            if (cameraActive) stopCamera();
            simModeActive = false;
            $('#vr-sim-watermark').classList.add('hidden');
            $('#vr-viewport-placeholder').classList.add('hidden');
            frameBufferCtx.drawImage(img, 0, 0, frameBufferCanvas.width, frameBufferCanvas.height);
            analyzeCurrentBufferFrame(false);
        });

        $$('.vr-sim-btn').forEach(btn => {
            btn.addEventListener('click', () => drawTestScene(btn.dataset.scene));
        });

        document.addEventListener('keydown', e => {
            if (!e.altKey) return;
            const k = e.key.toLowerCase();
            if (k === 'n') { e.preventDefault(); navActive ? stopNavigation() : startNavigation(); }
            else if (k === 'c') { e.preventDefault(); startCamera(); }
            else if (k === 'r') { e.preventDefault(); notifyManualReportDisabled(); }
            else if (k === 'e') { e.preventDefault(); triggerEmergencyAssistance(); }
            else if (k === 'l') { e.preventDefault(); speak(lastInstruction, { priority: 'ui' }); }
            else if (k === 'a') { e.preventDefault(); cycleAgeGroup(); }
        });

        window.addEventListener('storage', () => syncCampus(true));
        setInterval(() => syncCampus(true), 2500);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
