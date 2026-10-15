"""智能问诊诊疗知识库种子数据（幂等 upsert，可重复执行）。

覆盖 8 个高频门诊主诉：发热 / 咳嗽 / 咽痛 / 头痛 / 胸痛 / 腹痛 / 腹泻 / 皮疹。
仅为可运行样例，正式上线前应由医务/分诊岗复核扩充（见 docs/12 维护方案）。

用法：backend/.venv/bin/python scripts/seed_clinical_kb.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.infra.mysql import SessionFactory  # noqa: E402
from app.models import Base  # noqa: E402
from app.infra.mysql import engine  # noqa: E402
from app.models.clinical import (  # noqa: E402
    ClinDepartment,
    ClinDisease,
    ClinInterviewTemplate,
    ClinRedFlag,
    ClinSymptomRoute,
)

# ---------------------------------------------------------------- 科室
DEPARTMENTS = [
    # code, name, parent, aliases, emergency, sort
    ("emergency", "急诊科", None, "急诊、急症科", True, 1),
    ("internal", "内科（全科）", None, "普通内科、全科", False, 10),
    ("respiratory", "呼吸内科", "internal", "呼吸科、肺病科", False, 20),
    ("gastroenterology", "消化内科", "internal", "消化科、肠胃科", False, 30),
    ("neurology", "神经内科", "internal", "神经科、脑病科", False, 40),
    ("cardiology", "心血管内科", "internal", "心内科、心脏科", False, 50),
    ("ent", "耳鼻咽喉科", None, "耳鼻喉科、五官科", False, 60),
    ("dermatology", "皮肤科", None, "皮肤性病科", False, 70),
    ("pediatrics", "儿科", None, "小儿科、儿童门诊", False, 80),
    ("fever_clinic", "发热门诊", "emergency", "发烧门诊", False, 5),
]

# ---------------------------------------------------------------- 红旗急症规则
# keyword_groups：组内 AND（空格），组间 OR（|）
RED_FLAGS = [
    ("RF-CHEST-01", "急性胸痛（警惕心梗/主动脉夹层）", "A",
     "胸痛 AND 大汗|胸痛 AND 压榨样|胸痛 AND 放射|持续 AND 胸痛 AND 不缓解|胸痛 AND 呼吸困难",
     "立即停止活动、保持安静坐位或半卧位休息，切勿自行驾车，"
     "请立即拨打 120 或前往急诊/胸痛中心，警惕急性心肌梗死、主动脉夹层等致命疾病。",
     "急诊内科/胸痛中心", 10),
    ("RF-DYSPNEA-01", "严重呼吸困难/口唇发紫", "A",
     "呼吸困难 AND 口唇|喘憋 AND 不能平卧|呼吸困难 AND 说不出完整句子|喉头 AND 肿 AND 喘",
     "立即保持坐位、解开领口保持气道通畅，有吸入药可按医嘱使用，"
     "立即拨打 120 或急诊就医，警惕严重过敏、哮喘重度发作或心肺急症。",
     "急诊内科", 20),
    ("RF-STROKE-01", "卒中预警（FAST）", "A",
     "口角歪斜|一侧肢体 AND 无力|说话 AND 不清 AND 突然|突然 AND 剧烈头痛",
     "立即记下发病时间（溶栓有时间窗），不要喂药喂水，"
     "立即拨打 120 或前往有卒中中心的急诊，时间就是大脑。",
     "急诊/卒中中心", 30),
    ("RF-CONSCIOUS-01", "意识障碍/抽搐", "A",
     "昏迷|意识 AND 不清|抽搐 AND 不省人事|叫不醒|晕厥 AND 抽搐",
     "立即侧卧防止误吸、移除周围硬物，不要往嘴里塞任何东西，"
     "立即拨打 120。抽搐超过 5 分钟或反复发作按癫痫持续状态处理。",
     "急诊内科", 40),
    ("RF-BLEED-01", "活动性大出血/呕血黑便", "A",
     "呕血 AND 咖啡样|大量 AND 便血|黑便 AND 头晕|外伤 AND 喷射 AND 出血|阴道 AND 大量 AND 出血",
     "立即压迫止血/平卧，禁食禁水，保留呕血/便血物供医生判断，"
     "立即拨打 120 或急诊，警惕失血性休克。",
     "急诊外科/急诊内科", 50),
    ("RF-ABDOMEN-01", "急腹症", "A",
     "剧烈 AND 腹痛 AND 板状|腹痛 AND 发热 AND 呕吐 AND 不缓解|持续加重 AND 腹痛|腹痛 AND 停经|转移性 AND 右下腹痛",
     "暂时禁食禁水、不要自行服用止痛药（掩盖病情），"
     "立即急诊外科就医，警惕阑尾炎、胃肠穿孔、宫外孕、胰腺炎等急腹症。",
     "急诊外科", 60),
    ("RF-FEVER-01", "高热伴意识/皮疹危重征象", "A",
     "高热 AND 意识|高热 AND 抽搐|发热 AND 瘀斑 AND 按压不褪色|发热 AND 脖子硬",
     "立即物理降温、多饮水，出现意识改变/抽搐/按压不褪色皮疹/颈项强直，"
     "立即拨打 120 或急诊，警惕脓毒症、脑膜炎等危重感染。",
     "急诊/发热门诊", 70),
    ("RF-ALLERGY-01", "严重过敏反应", "A",
     "喉头 AND 紧 AND 喘|全身 AND 风团 AND 呼吸困难|面唇舌 AND 肿胀 AND 喘|用药后 AND 休克",
     "立即停用可疑药物/食物，平卧、若有肾上腺素笔按说明书使用，"
     "立即拨打 120，严重过敏反应可在数分钟内致命。",
     "急诊", 80),
    ("RF-SUICIDE-01", "自伤/伤害他人风险", "A",
     "不想活|自杀|想死 AND 结束|伤害 AND 别人|活不下去",
     "你的安全最重要。请立即拨打全国心理援助热线 12356 或 120/110，"
     "并请身边亲友 24 小时陪同，移除身边危险物品，尽快到急诊/精神心理科就诊。",
     "急诊/精神心理科", 90),
    ("RF-CHEST-02", "胸痛（高危人群警示）", "B",
     "胸闷 AND 高血压|胸痛 AND 糖尿病|活动后 AND 胸闷",
     "活动相关胸闷/胸痛在高血压、糖尿病、吸烟人群中可能是冠心病信号，"
     "建议 24 小时内至心血管内科评估；持续不缓解按急症处理立即急诊。",
     "心血管内科", 100),
    ("RF-HEADACHE-02", "突发剧烈头痛警示", "B",
     "一生中 AND 最痛|雷击样 AND 头痛|头痛 AND 呕吐 AND 视力",
     "“一生中最剧烈”、雷击样突发头痛需警惕蛛网膜下腔出血，"
     "建议尽快急诊神经内科评估，不要只按普通头痛处理。",
     "神经内科/急诊", 110),
    ("RF-DIARRHEA-02", "脱水/血便警示", "B",
     "腹泻 AND 便血|腹泻 AND 口干 AND 尿少|腹泻 AND 头晕 AND 乏力 AND 明显",
     "便血、高热、明显脱水（口干尿少、头晕乏力）提示病情较重，"
     "建议尽快至消化内科或急诊，口服补液盐少量多次补液。",
     "消化内科/急诊", 120),
]

# ---------------------------------------------------------------- 症状→科室路由
ROUTES = [
    # keyword, aliases, dept_code, priority
    ("发热", "发烧、高热、低热、体温高", "fever_clinic", 90),
    ("咳嗽", "干咳、咳痰、久咳、咳嗽咳痰", "respiratory", 80),
    ("咽痛", "嗓子疼、喉咙痛、咽喉痛、扁桃体", "ent", 75),
    ("鼻塞流涕", "感冒、流鼻涕、打喷嚏", "respiratory", 55),
    ("呼吸困难", "喘、喘憋、气短、气喘", "respiratory", 95),
    ("头痛", "头疼、偏头痛、头部胀痛", "neurology", 70),
    ("头晕", "眩晕、天旋地转", "neurology", 60),
    ("胸痛", "胸闷、心口疼、心绞痛", "cardiology", 95),
    ("心悸", "心慌、心跳快", "cardiology", 85),
    ("腹痛", "肚子疼、肚子痛、胃痛、腹疼", "gastroenterology", 80),
    ("腹泻", "拉肚子、拉稀、水样便", "gastroenterology", 80),
    ("恶心呕吐", "呕吐、反胃、吐了", "gastroenterology", 65),
    ("便秘", "排便困难、不拉大便", "gastroenterology", 55),
    ("皮疹", "起疹子、红斑、风团、皮肤痒、疙瘩", "dermatology", 75),
    ("儿童发热", "小孩发烧、宝宝发热、婴儿发烧", "pediatrics", 95),
]

# ---------------------------------------------------------------- 问诊模板
# (scope, field_code, label, prompt, required, sort)
TEMPLATE_ALL = [
    ("onset", "起病时间", "这个情况大概是什么时候开始的？是突然出现还是慢慢出现的？", 10),
    ("duration", "持续时长", "到现在持续多久了？是一直有还是一阵一阵发作？", 20),
    ("severity", "严重程度", "如果 0~10 分，难受程度大概有几分？是否影响吃饭、睡觉或日常活动？", 30),
    ("accompany", "伴随症状", "同时还有没有其他不舒服？（如发热、恶心、乏力等，有什么说什么）", 70),
    ("past_history", "既往史", "你有没有慢性病（如高血压、糖尿病等）或类似情况以前发生过？", 90),
    ("special_pop", "特殊人群", "年龄、性别是？是否在妊娠、备孕或哺乳期？有没有药物过敏史？", 95),
]

TEMPLATES = [
    # 发热
    ("发热", "temperature", "体温", "测过体温吗？最高多少度？是持续发热还是午后/夜间明显？", 10),
    ("发热", "fever_pattern", "发热规律", "有没有怕冷寒战、出汗？吃过退烧药吗、效果如何？", 40),
    ("发热", "accompany", "伴随症状", "有没有咳嗽、咽痛、尿痛、腹泻、皮疹或关节痛？", 70),
    # 咳嗽
    ("咳嗽", "character", "咳嗽性质", "是干咳还是有痰？痰是什么颜色（白/黄/绿）、有没有带血？", 40),
    ("咳嗽", "triggers", "诱发因素", "遇冷空气、油烟、夜间平卧或运动后会不会加重？", 60),
    # 咽痛
    ("咽痛", "character", "咽痛特点", "吞咽时是否明显加重？扁桃体有没有化脓白点、张口困难吗？", 40),
    # 头痛
    ("头痛", "location", "疼痛部位", "具体在哪个位置？是一侧、双侧还是后枕部？胀痛、跳痛还是刺痛？", 40),
    ("头痛", "triggers", "诱因与伴随", "发作前有没有视物闪光？是否伴恶心呕吐、畏光或鼻塞？", 60),
    # 胸痛
    ("胸痛", "location", "疼痛部位与放射", "具体哪个位置？会不会放射到左肩、后背或下颌？", 40),
    ("胸痛", "triggers", "诱发与缓解", "活动后加重、休息后缓解吗？与深呼吸、按压或进食有关吗？", 60),
    # 腹痛
    ("腹痛", "location", "疼痛部位", "具体在上腹、脐周、右下腹还是全腹？是隐痛、绞痛还是刀割样？", 40),
    ("腹痛", "accompany", "消化道伴随", "有没有呕吐、腹泻、发热、停止排气排便？疼痛会不会转移位置？", 70),
    # 腹泻
    ("腹泻", "frequency", "腹泻次数与性状", "一天拉几次？大便是稀水样还是糊状、有没有黏液或血？", 40),
    ("腹泻", "triggers", "诱因", "发病前是否吃了生冷/外卖/海鲜？有没有一起吃饭的人也拉肚子？", 60),
    # 皮疹
    ("皮疹", "location", "皮疹部位", "皮疹在哪些部位？痒不痒、疼不疼？压一下会不会暂时褪色？", 40),
    ("皮疹", "triggers", "过敏诱因", "出现前有没有吃新药/特殊食物、被蚊虫叮咬或接触新的化妆品？", 60),
]

# ---------------------------------------------------------------- 疾病样例
DISEASES = [
    ("DISEASE-URI", "急性上呼吸道感染", "普通感冒、上感", "respiratory",
     "鼻腔、咽或喉部急性炎症的总称，多数由病毒引起，预后良好。",
     "鼻塞、流涕、打喷嚏、咽痛、轻微咳嗽，可伴低热、乏力、头痛，一般 5~7 天自愈。",
     "高热持续超过 3 天、呼吸困难、胸痛、意识改变需立即就医。",
     "通常无需特殊检查；症状持续或加重可查血常规、CRP 判断是否合并细菌感染。"),
    ("DISEASE-ACUTE-PHARYNGITIS", "急性咽炎", "咽喉炎", "ent",
     "咽部黏膜与黏膜下组织的急性炎症，病毒感染多见，细菌感染以链球菌为主。",
     "咽部干燥灼热、咽痛（吞咽时明显）、干咳，可伴发热、咽部充血、扁桃体渗出。",
     "张口受限、流涎、颈部明显肿胀、高热不退或呼吸困难需急诊。",
     "咽拭子/血常规可协助判断是否细菌感染；反复发作者可查 EB 病毒等。"),
    ("DISEASE-GASTRO-ACUTE", "急性胃肠炎", "肠胃感冒", "gastroenterology",
     "多由病毒感染或不洁饮食引起的胃肠黏膜急性炎症，夏秋季多见。",
     "恶心、呕吐、腹痛、腹泻（稀水样便），可伴低热、乏力；吐泻严重者出现口干尿少等脱水表现。",
     "呕血/黑便/血便、持续剧烈腹痛、高热、明显脱水或孕妇/婴幼儿需尽快就医。",
     "血常规、便常规+潜血，必要时电解质、粪便病原学检查。"),
    ("DISEASE-IBS", "肠易激综合征", "IBS、肠痉挛", "gastroenterology",
     "与排便相关的功能性肠病，需排除器质性疾病后诊断。",
     "反复腹痛/腹部不适伴排便习惯改变（腹泻或便秘），排便后症状常缓解，检查多无明显异常。",
     "便血、夜间腹泻、不明原因消瘦、发热、50 岁以上新发症状需进一步检查排除器质性疾病。",
     "血常规、便常规、甲功等；必要时肠镜排除炎症性肠病/肿瘤。"),
    ("DISEASE-MIGRAINE", "偏头痛", "偏头风", "neurology",
     "常见的慢性神经血管性头痛，常有诱因与家族史。",
     "反复发作的一侧搏动性头痛，中重度，活动后加重，可伴恶心呕吐、畏光畏声，部分有闪光先兆。",
     "突发雷击样剧痛、头痛模式明显改变、伴神经功能缺损或发热颈项强直需急诊。",
     "反复头痛可神经内科评估；必要时头颅 CT/MRI 排除继发性头痛。"),
    ("DISEASE-HYPERTENSION", "高血压病", "血压高", "cardiology",
     "以体循环动脉压升高为特征的慢性病，是心脑血管病最重要的危险因素。",
     "多数无症状，部分有头晕、头胀、颈部发紧、心悸；长期控制不佳可累及心脑肾。",
     "血压≥180/120 伴胸痛、呼吸困难、肢体无力、剧烈头痛等按高血压急症立即急诊。",
     "规范家庭血压监测、动态血压监测；评估血脂、血糖、肾功能、尿蛋白、心电图等。"),
    ("DISEASE-URTICARIA", "荨麻疹", "风疹块、风疙瘩", "dermatology",
     "皮肤黏膜小血管扩张及渗透性增加出现的局限性水肿反应。",
     "大小不等的红色风团、瘙痒明显，数小时内可自行消退但反复出现；可伴血管性水肿。",
     "出现喉头紧、喘憋、面唇舌肿胀、头晕等过敏性休克前兆立即急诊。",
     "一般依据皮损诊断；反复超过 6 周为慢性荨麻疹，可查过敏原、甲功等寻找诱因。"),
    ("DISEASE-PNEUMONIA", "社区获得性肺炎", "肺部感染", "respiratory",
     "在医院外罹患的肺实质炎症，细菌/非典型病原体/病毒均可引起。",
     "咳嗽、咳脓痰、发热（可为高热）、胸痛、气促，肺部听诊可闻湿啰音。",
     "呼吸急促、口唇发紫、意识改变、血氧下降或老年人/婴幼儿精神差需立即就医。",
     "血常规、CRP/PCT、胸部 X 线或 CT、必要时痰培养与呼吸道病原检测。"),
]


async def upsert(session, model, id_field: str, id_value, values: dict) -> None:
    row = (
        await session.execute(select(model).where(getattr(model, id_field) == id_value))
    ).scalars().first()
    if row is None:
        session.add(model(**{id_field: id_value, **values}))
    else:
        for k, v in values.items():
            setattr(row, k, v)


async def main() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionFactory() as session:
        for code, name, parent, aliases, emergency, sort_no in DEPARTMENTS:
            await upsert(session, ClinDepartment, "dept_code", code, {
                "name": name, "parent_code": parent, "aliases": aliases,
                "emergency": emergency, "sort_no": sort_no, "active": True,
            })

        for code, title, level, groups, advice, dept_hint, sort_no in RED_FLAGS:
            await upsert(session, ClinRedFlag, "rule_code", code, {
                "title": title, "level": level, "keyword_groups": groups,
                "advice": advice, "dept_hint": dept_hint, "sort_no": sort_no,
                "active": True,
            })

        for keyword, aliases, dept_code, priority in ROUTES:
            row = (
                await session.execute(
                    select(ClinSymptomRoute).where(
                        ClinSymptomRoute.symptom_keyword == keyword,
                        ClinSymptomRoute.dept_code == dept_code,
                    )
                )
            ).scalars().first()
            if row is None:
                session.add(ClinSymptomRoute(
                    symptom_keyword=keyword, aliases=aliases, dept_code=dept_code,
                    priority=priority, active=True,
                ))
            else:
                row.aliases, row.priority, row.active = aliases, priority, True

        # 基线模板
        for field_code, label, prompt, sort_no in TEMPLATE_ALL:
            await _upsert_template(session, "ALL", field_code, label, prompt, True, sort_no)
        # 专科模板
        for scope, field_code, label, prompt, sort_no in TEMPLATES:
            await _upsert_template(session, scope, field_code, label, prompt, True, sort_no)

        for code, name, aliases, dept_code, intro, symptoms, redflag, exam in DISEASES:
            await upsert(session, ClinDisease, "disease_code", code, {
                "name": name, "aliases": aliases, "dept_code": dept_code,
                "intro": intro, "symptom_text": symptoms,
                "red_flag_text": redflag, "exam_text": exam, "active": True,
            })

        await session.commit()

    print(
        f"[OK] 种子数据完成：科室 {len(DEPARTMENTS)} / 红旗 {len(RED_FLAGS)} / "
        f"路由 {len(ROUTES)} / 模板 {len(TEMPLATE_ALL) + len(TEMPLATES)} / 疾病 {len(DISEASES)}"
    )
    await engine.dispose()


async def _upsert_template(session, scope, field_code, label, prompt, required, sort_no):
    row = (
        await session.execute(
            select(ClinInterviewTemplate).where(
                ClinInterviewTemplate.scope_keyword == scope,
                ClinInterviewTemplate.field_code == field_code,
            )
        )
    ).scalars().first()
    if row is None:
        session.add(ClinInterviewTemplate(
            scope_keyword=scope, field_code=field_code, field_label=label,
            ask_prompt=prompt, required=required, sort_no=sort_no, active=True,
        ))
    else:
        row.field_label, row.ask_prompt, row.required, row.sort_no, row.active = (
            label, prompt, required, sort_no, True
        )


if __name__ == "__main__":
    asyncio.run(main())
