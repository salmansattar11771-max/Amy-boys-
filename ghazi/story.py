# -*- coding: utf-8 -*-
"""Commander Ghazi - Episode 1: segments (voice, text, clips, motion, scene prompt)."""
CHARS = {
 "c1": "a 12 year old Pakistani boy, short black hair, sweating, fearless determined dark eyes, plain white cotton kurta shalwar",
 "c2": "an elderly Pakistani grandfather around 70, long white beard, weathered face with deep lines, stern eyes, brown wool shawl and turban",
 "c3": "a 22 year old handsome Pakistani man, 6 feet tall, broad shoulders, muscular athletic build, fair glowing complexion, short black hair, sharp deep eyes, black shirt",
 "c4": "a beautiful stylish Pakistani university girl, long wavy brown hair, fashionable dress, elegant makeup, intense jealous eyes",
 "c5": "a beautiful graceful Pakistani girl, long black hair, white dupatta, light blue dress, gentle intelligent eyes, carrying books",
 "c6": "rough Pakistani gangsters in dark clothes, stubble, menacing faces, holding heavy iron rods",
}
STYLE = "cinematic photorealistic film still, ultra detailed, dramatic lighting, shallow depth of field, 16:9"
SHOTS = ["wide establishing shot", "medium shot", "close-up on face", "over-the-shoulder shot", "low angle heroic shot",
         "detail shot", "side profile close-up", "high angle shot"]
# (id, voice, pitch, rate, n_clips, motion, chars, scene, text)
SEGS = [
 (1, "ur-PK-AsadNeural", "-6Hz", "-8%", 6, "zin", ["c1", "c2"],
  "an ancient mountain fortress courtyard at night, a blazing blacksmith furnace with glowing red coals and iron rods, the boy and his grandfather facing each other",
  '''قسط نمبر 1: فولاد کا جسم، سحر انگیز حسن۔
پہاڑوں کی گود میں بسا ایک ویران قلعہ... اور رات کا وہ سناٹا جو کسی بڑے طوفان سے پہلے چھا جاتا ہے۔ اس حویلی کے صحن میں آگ کی ایک بھٹی دہک رہی تھی، جہاں سرخ انگاروں کے درمیان لوہے کے موٹے راڈز تپ کر شعلے اگل رہے تھے۔ وہاں کھڑا تھا صرف بارہ سال کا غازی... پسینے میں شرابور، مگر آنکھوں میں ذرا بھی ڈر نہیں۔ اس کے سامنے اس کے دادا جان، بابا شیر دل کھڑے تھے، جن کے چہرے پر وقت کی لکیریں اور آنکھوں میں چٹان جیسی سختی تھی۔'''),
 (2, "ur-PK-AsadNeural", "-18Hz", "-12%", 4, "zin", ["c2", "c1"],
  "extreme close-ups of the stern grandfather speaking by firelight, the boy listening bravely",
  '''"غازی! عام انسان درد سے ٹوٹ جاتا ہے، چیخ اٹھتا ہے، مگر تجھے درد کو اپنا غلام بنانا ہے۔ جب دنیا تجھ پر وار کرے، تو چوٹ تجھے نہیں لگنی چاہیے... چوٹ وار کرنے والے کو لگنی چاہیے!"'''),
 (3, "ur-PK-AsadNeural", "-3Hz", "+0%", 10, "punch", ["c1", "c2"],
  "the boy stands tall and unflinching in front of the glowing furnace with sparks flying through the air, the grandfather holds tongs with a glowing iron rod at a distance, intense firelight, determined expression, no injury shown",
  '''دادا جان نے دہکتا ہوا لوہے کا راڈ اٹھایا اور غازی کے سینے اور بازوؤں پر رکھ دیا۔ ہوا میں ہلکی سی چنگاری اڑی، مگر غازی کے ہونٹوں سے "اُف" تک نہ نکلی۔ اس نے دانت بھینچ کر اس تپتے ہوئے درد کو اپنے اندر جذب کر لیا۔ یہ کوئی عام تربیت نہیں تھی؛ یہ ایک ایسے وجود کے گھڑے جانے کا آغاز تھا، جس کا جسم لوہے کی طرح نہیں، بلکہ لوہے سے بھی کہیں زیادہ سخت اور ناقابلِ شکست بننے جا رہا تھا۔'''),
 (4, "ur-PK-AsadNeural", "+0Hz", "-4%", 11, "panr", ["c3"],
  "a luxury university campus entrance in golden evening light, the young man steps out of a black car in a black shirt and everyone turns to look",
  '''دس سال کا عرصہ بیت گیا۔ وقت نے کرشمہ دکھایا اور وہی بارہ سالہ لڑکا اب بائیس سال کا کمانڈر غازی بن چکا تھا۔ قد پورے چھ فٹ، چوڑے شانے، کسرتی اور پتھر جیسا تراشا ہوا جسم، اور دودھ جیسی اجلی، دمکتی ہوئی رنگت۔
جب غازی سیاہ شرٹ میں ملبوس اپنی گاڑی سے باہر نکلتا، تو جیسے ماحول بدل جاتا۔ اس کے چلنے کا انداز، اس کے قدموں کا وقار، اور اس کی بات چیت کا دھیمہ مگر پرکشش لہجہ ایسا تھا کہ دیکھنے والوں کے حواس اڑ جاتے۔ اس کے اندر قدرت نے ایک ایسی فطری، مقناطیسی کشش رکھ دی تھی کہ جو بھی ایک بار اسے دیکھتا، اپنے حواس کھو بیٹھتا اور نادانستہ طور پر اپنا دل ہار بیٹھتا۔'''),
 (5, "ur-PK-AsadNeural", "+1Hz", "+2%", 7, "panl", ["c4", "c3"],
  "a college corridor and lawn full of admiring girls staring at the young man walking by, one stylish girl frozen in shock as her glass slips and shatters on the floor",
  '''کالج اور شہر کے پوش حلقوں میں غازی کے چرچے کسی طوفان کی طرح پھیل چکے تھے۔ جب وہ کوریڈور یا لان سے گزرتا، تو لڑکیوں کی نظریں اس کے چہرے اور اس کے مضبوط جسم پر جم کر رہ جاتیں۔ کوئی اس کی آنکھوں کے سحر میں کھو جاتی، تو کوئی اس کے چلنے کے انداز پر فدا ہو جاتی۔ ماہ نور، جو خود کو سب سے حسین اور بااثر سمجھتی تھی، غازی کو دیکھتے ہی دنگ رہ گئی۔ اس کے ہاتھ سے گلاس پھسل کر فرش پر گرا اور ٹوٹ گیا، مگر اسے خبر تک نہ ہوئی۔ اس کی آنکھوں میں غازی کو پانے کی دیوانگی اور دوسری لڑکیوں کے لیے شدید حسد سلگنے لگا۔'''),
 (6, "ur-PK-UzmaNeural", "+4Hz", "+5%", 7, "zin", ["c4"],
  "tight dramatic close-ups of the jealous stylish girl whispering with burning envy in her eyes, other girls blurred behind her",
  '''"یہ کیسا جادو ہے؟ ہر لڑکی کی نظریں اسی پر ٹکی ہیں... مگر یہ صرف میرا ہے۔ جس نے بھی اس کی طرف دیکھا، میں اسے چھوڑوں گی نہیں۔"'''),
 (7, "ur-PK-AsadNeural", "-2Hz", "-6%", 13, "zout", ["c5", "c3"],
  "a graceful girl hurrying with books in a college hallway collides with the young man, he catches her hand just before she falls, their eyes meet, soft romantic light",
  '''اسی ہنگامے کے بیچ زرمینہ کتابیں سنبھالے تیزی سے آگے بڑھ رہی تھی۔ زرمینہ نہایت حسین، باوقار اور سمجھدار لڑکی تھی، جو عام طور پر کسی کی طرف مڑ کر نہیں دیکھتی تھی۔ مگر آج تقدیر نے کچھ اور ہی لکھ رکھا تھا۔
اچانک وہ غازی سے ٹکرا گئی۔ توازن بگڑا اور وہ زمین پر گرنے ہی والی تھی کہ غازی نے بجلی کی سی تیزی سے آگے بڑھ کر اس کا ہاتھ تھام لیا۔
جیسے ہی زرمینہ نے سر اٹھا کر غازی کو دیکھا، اس کی سانسیں جیسے تھم گئیں۔ غازی کی گورا، شفاف رنگت، اس کی گہری، پرکشش آنکھیں، اور اس کے ہاتھ کی فولادی گرفت... زرمینہ کے حواس معطل ہو گئے۔ وہ ایک پل کے لیے بھول گئی کہ وہ کہاں کھڑی ہے۔ اس کے دل میں ایک عجیب سی لہر دوڑ گئی—خوف، حیرت اور پہلی نظر کی محبت کا ایک انوکھا امتزاج۔'''),
 (8, "ur-PK-AsadNeural", "-10Hz", "-8%", 3, "zin", ["c3"],
  "steady hero close-up of the calm confident young man in a black shirt speaking softly, warm light",
  '''"ذرا سنبھل کر چلا کریں... ہر ٹکر اتنی آسان نہیں ہوتی۔"'''),
 (9, "ur-PK-AsadNeural", "-1Hz", "-2%", 6, "panr", ["c3", "c5", "c4"],
  "the young man walks away at sunset while the graceful girl stands still watching him, a jealous stylish girl and her friends glaring in the background",
  '''یہ کہہ کر غازی آگے بڑھ گیا، مگر زرمینہ وہیں کھڑی رہ گئی۔ اس کی نگاہیں دور جاتے ہوئے غازی کا پیچھا کر رہی تھیں، جبکہ چند قدم کے فاصلے پر کھڑی ماہ نور اور باقی لڑکیاں اس قربت کو دیکھ کر حسد کی آگ میں جل رہی تھیں۔'''),
 (10, "ur-PK-AsadNeural", "-2Hz", "+7%", 5, "zin", ["c3", "c6"],
  "a dark city road at night, four black cars block the way, a dozen dangerous men step out holding heavy iron rods, the young man stands alone",
  '''شام ڈھل چکی تھی اور رات کی تاریکی سڑکوں پر پھیل رہی تھی۔ غازی اپنی منزل کی طرف بڑھ رہا تھا کہ اچانک چار سیاہ گاڑیوں نے اس کا راستہ روک لیا۔ گاڑیوں سے درجن بھر خطرناک غنڈے نکلے، جن کے ہاتھوں میں لوہے کے بھاری راڈز اور ہتھیار تھے۔ یہ سکندر شاہ کے آدمی تھے، جسے غازی کی بڑھتی ہوئی مقبولیت اور طاقت کھٹک رہی تھی۔'''),
 (11, "ur-PK-AsadNeural", "-8Hz", "+5%", 2, "punch", ["c6"],
  "sharp close-up of a menacing gangster leader sneering, night street, headlights glare",
  '''"بڑا حسین اور طاقتور بنتا ہے! آج تیرے جسم کا سارا غرور توڑ دیں گے۔"'''),
 (12, "ur-PK-AsadNeural", "-2Hz", "+6%", 17, "punch", ["c3", "c6"],
  "a street fight at night, the calm muscular young man stands unmoved as an iron rod bends against his shoulder, the attacker recoils in pain, thugs stunned, sparks and dust, the young man defeats the whole gang",
  '''غازی بالکل پرسکون کھڑا رہا۔ اس کے چہرے پر نہ خوف تھا، نہ گھبراہٹ۔ ایک غنڈے نے پوری طاقت سے لوہے کا بھاری راڈ غازی کے سینے اور کندھے پر دے مارا۔
زوردار دھماکے کی آواز گونجی... مگر ہوا کیا؟ غازی ہلا تک نہیں! اس کے دادا کی دی ہوئی تربیت نے اس کے جسم کو لوہے سے بھی زیادہ سخت بنا دیا تھا۔ وہ بھاری راڈ غازی کے جسم سے ٹکرا کر مڑ گیا، اور مارنے والے غنڈے کے اپنے ہاتھ اور بازو میں ایسا شدید جھٹکا اور درد اٹھا کہ وہ چیختا ہوا زمین پر لوٹ گیا۔
باقی غنڈوں کی آنکھیں پھٹی کی پھٹی رہ گئیں۔ ایک عام انسان کو ایسی ضرب لگتی تو دس دن ہوش نہ آتا، مگر یہاں وار کرنے والا خود درد سے تڑپ رہا تھا۔ غازی آگے بڑھا اور اس کے چند ہی مہلک اور فولادی واروں نے پورے گروہ کو زمین بوس کر دیا۔'''),
 (13, "ur-PK-AsadNeural", "-6Hz", "-7%", 5, "susp", ["c3", "c2"],
  "after the fight, the young man stands silently on the dark empty road among fallen men, his phone lights up with an incoming call from Dada Jan, tense mood",
  '''معرکہ ختم ہو چکا تھا۔ غازی خاموشی سے کھڑا تھا کہ اچانک اس کا فون بج اٹھا۔ اسکرین پر نام ابھرا: "دادا جان"۔
غازی نے فون کان سے لگایا۔ دوسری طرف دادا جان کی آواز سنجیدہ اور لرزتی ہوئی تھی۔'''),
 (14, "ur-PK-AsadNeural", "-16Hz", "-10%", 4, "zin", ["c3", "c2", "c5"],
  "dramatic split composition: the young man listening on the phone with a shocked serious face, the stern grandfather speaking by lamplight, the graceful girl's portrait in his memory",
  '''"غازی... جس لڑکی کا ہاتھ تم نے آج تھاما تھا، وہ زرمینہ ہمارے سب سے بڑے دشمن کی بیٹی ہے۔ اب تمہارے سامنے سب سے بڑا امتحان ہے—فولادی تربیت کا فرض یا دل کی کشش؟"'''),
 (15, "ur-PK-AsadNeural", "-7Hz", "-10%", 2, "susp", ["c3"],
  "deep cliffhanger close-up of the young man's intense eyes in the dark night, a distant storm gathering, vignette",
  '''فون کٹ گیا... اور رات کے سناٹے میں کمانڈر غازی کی گہری آنکھیں ایک نئے، خطرناک طوفان کی طرف دیکھ رہی تھیں۔'''),
]
assert sum(s[4] for s in SEGS) == 102
