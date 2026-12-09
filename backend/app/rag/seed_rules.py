"""质控规范初始条文（种子数据）。

口径说明：
- writing_basic：摘自《病历书写基本规范》（卫医政发〔2010〕11 号）公开条文；
- national_emr：摘自《电子病历应用管理规范（试行）》（国卫办医发〔2017〕8 号）；
- zhejiang_score：评分维度模板，need_confirm=True，分值留空，
  需医院用官方《浙江省住院病历质量检查评分表》逐条核对替换；
- hospital_internal：院内规则模板，由医院质控科补充。
"""

SEED_RULES: list[dict] = [
    # ============ 一、病历书写基本规范（2010） ============
    {
        "rule_code": "WB-003",
        "source": "writing_basic",
        "version": "2010",
        "chapter": "第一章 基本要求",
        "title": "病历书写总体要求",
        "content": "病历书写应当客观、真实、准确、及时、完整、规范。",
        "severity": "A",
        "check_dimension": "format",
    },
    {
        "rule_code": "WB-006",
        "source": "writing_basic",
        "version": "2010",
        "chapter": "第一章 基本要求",
        "title": "书写文字与时间记录要求",
        "content": "病历书写应使用中文，通用的外文缩写和无正式中文译名的症状、体征、疾病名称等可以使用外文。"
        "记录日期应当使用阿拉伯数字和公历，记录时间应当具体到分钟。",
        "severity": "C",
        "check_dimension": "format",
    },
    {
        "rule_code": "WB-007",
        "source": "writing_basic",
        "version": "2010",
        "chapter": "第二章 门（急）诊病历 / 住院病历",
        "title": "入院记录完成时限（24小时）",
        "content": "入院记录、再次或多次入院记录应当于患者入院后24小时内完成；"
        "24小时内入出院记录应当于患者出院后24小时内完成；"
        "24小时内入院死亡记录应当于患者死亡后24小时内完成。",
        "severity": "B",
        "check_dimension": "timeliness",
    },
    {
        "rule_code": "WB-008",
        "source": "writing_basic",
        "version": "2010",
        "chapter": "第二章 住院病历",
        "title": "首次病程记录完成时限（8小时）",
        "content": "首次病程记录是指患者入院后由经治医师或值班医师书写的第一次病程记录，"
        "应当在患者入院8小时内完成。首次病程记录内容包括病例特点、拟诊讨论（病例特点、诊断依据及鉴别诊断）、"
        "诊疗计划等，并由经治医师或值班医师签名。",
        "severity": "B",
        "check_dimension": "timeliness",
    },
    {
        "rule_code": "WB-010",
        "source": "writing_basic",
        "version": "2010",
        "chapter": "第一章 基本要求",
        "title": "知情同意书签署要求",
        "content": "对需取得患者书面同意方可进行的医疗活动，应当由患者本人签署知情同意书。"
        "患者不具备完全民事行为能力时，应当由其法定代理人签字；患者因病无法签字时，"
        "应当由其授权的人员签字；为抢救患者，在法定代理人或被授权人无法及时签字的情况下，"
        "可由医疗机构负责人或者授权的负责人签字。",
        "severity": "A",
        "check_dimension": "consent",
    },
    {
        "rule_code": "WB-016",
        "source": "writing_basic",
        "version": "2010",
        "chapter": "第二章 住院病历",
        "title": "住院病历内容构成（完整性依据）",
        "content": "住院病历内容包括住院病案首页、入院记录、病程记录、手术同意书、麻醉同意书、"
        "输血治疗知情同意书、特殊检查（特殊治疗）同意书、病危（重）通知书、医嘱单、辅助检查报告单、"
        "体温单、医学影像检查资料、病理资料、护理记录、出院记录等。",
        "severity": "B",
        "check_dimension": "completeness",
    },
    {
        "rule_code": "WB-020",
        "source": "writing_basic",
        "version": "2010",
        "chapter": "第二章 住院病历",
        "title": "出院记录与死亡记录完成时限",
        "content": "出院记录应当在患者出院后24小时内完成；死亡记录应当在患者死亡后24小时内完成。"
        "死亡病例讨论记录应当在患者死亡后一周内完成。",
        "severity": "B",
        "check_dimension": "timeliness",
    },
    {
        "rule_code": "WB-022-3",
        "source": "writing_basic",
        "version": "2010",
        "chapter": "第二章 病程记录",
        "title": "上级医师查房记录时限与内容",
        "content": "主治医师首次查房记录应当于患者入院48小时内完成。查房记录内容包括查房医师的姓名、"
        "专业技术职务、补充的病史和体征、诊断依据与鉴别诊断的分析及诊疗计划等。",
        "severity": "B",
        "check_dimension": "timeliness",
    },
    {
        "rule_code": "WB-022-4",
        "source": "writing_basic",
        "version": "2010",
        "chapter": "第二章 病程记录",
        "title": "日常病程记录书写频次",
        "content": "日常病程记录：对病危患者应当根据病情变化随时书写，每天至少1次；"
        "对病重患者至少2天记录一次；对病情稳定的患者至少3天记录一次。",
        "severity": "B",
        "check_dimension": "timeliness",
    },
    {
        "rule_code": "WB-022-6",
        "source": "writing_basic",
        "version": "2010",
        "chapter": "第二章 病程记录",
        "title": "抢救记录补记时限（6小时）",
        "content": "抢救记录是指患者病情危重，采取抢救措施时作的记录。记录抢救时间应当具体到分钟。"
        "因抢救急危患者，未能及时书写病历的，有关医务人员应当在抢救结束后6小时内据实补记，"
        "并加以注明。",
        "severity": "A",
        "check_dimension": "timeliness",
    },
    {
        "rule_code": "WB-022-13",
        "source": "writing_basic",
        "version": "2010",
        "chapter": "第二章 病程记录",
        "title": "手术记录完成时限与书写人",
        "content": "手术记录应当由手术者书写，特殊情况下由第一助手书写时，应有手术者签名。"
        "手术记录应当在术后24小时内完成。内容包括一般项目、术前诊断、术中诊断、手术经过、"
        "标本处理等。",
        "severity": "B",
        "check_dimension": "timeliness",
    },
    {
        "rule_code": "WB-028",
        "source": "writing_basic",
        "version": "2010",
        "chapter": "第二章 医嘱单",
        "title": "医嘱书写与取消规范",
        "content": "医嘱内容应当准确、清楚，每项医嘱应当只包含一个内容，并注明下达时间，具体到分钟。"
        "医嘱不得涂改。需要取消时，应当使用红色墨水标注“取消”字样并用红色墨水签全名及取消时间。"
        "一般情况下，医师不得下达口头医嘱。因抢救急危患者需要下达口头医嘱时，护士应当复诵一遍。"
        "抢救结束后，医师应当即刻据实补记医嘱。",
        "severity": "B",
        "check_dimension": "format",
    },
    # ============ 二、国家电子病历管理规范（2017 试行） ============
    {
        "rule_code": "EMR-2017-08",
        "source": "national_emr",
        "version": "2017试行",
        "chapter": "电子病历管理",
        "title": "身份标识与电子签名",
        "content": "医疗机构应当为申请人（医务人员）设置本机构电子病历系统的身份标识，并确定其使用权限。"
        "电子病历系统应当为患者建立个人信息数据库并授予唯一标识。医务人员电子病历记录经电子签名后归档生效，"
        "不得将本人身份标识提供给他人使用。",
        "severity": "A",
        "check_dimension": "consent",
    },
    {
        "rule_code": "EMR-2017-16",
        "source": "national_emr",
        "version": "2017试行",
        "chapter": "电子病历管理",
        "title": "归档后修改留痕要求",
        "content": "电子病历归档后原则上不得修改，特殊情况下确需修改的，"
        "经医疗机构医务管理部门批准后进行修改并保留修改痕迹（修改人、修改时间、修改内容可追溯）。",
        "severity": "A",
        "check_dimension": "consistency",
    },
    {
        "rule_code": "EMR-2017-19",
        "source": "national_emr",
        "version": "2017试行",
        "chapter": "电子病历保存",
        "title": "电子病历保存年限",
        "content": "门（急）诊电子病历保存时间，自患者最后一次就诊之日起不少于15年；"
        "住院电子病历保存时间，自患者最后一次出院之日起不少于30年。",
        "severity": "B",
        "check_dimension": "completeness",
    },
    # ============ 三、浙江省住院病历质量检查评分表（模板·待核对） ============
    {
        "rule_code": "ZJ-TPL-01",
        "source": "zhejiang_score",
        "version": "模板v1-待核对",
        "chapter": "【模板】入院记录",
        "title": "【模板待核对】入院记录及时性与完整性评分",
        "content": "【模板条文，需按官方《浙江省住院病历质量检查评分表》核对扣分值】"
                   "检查入院记录是否在入院24小时内完成；"
        "主诉、现病史、既往史、体格检查、辅助检查、初步诊断、书写医师签名等要素是否完整规范。",
        "severity": "B",
        "score_weight": None,
        "check_dimension": "completeness",
        "need_confirm": True,
    },
    {
        "rule_code": "ZJ-TPL-02",
        "source": "zhejiang_score",
        "version": "模板v1-待核对",
        "chapter": "【模板】病程记录",
        "title": "【模板待核对】首次病程记录与三级查房评分",
        "content": "【模板条文，需按官方评分表核对】首次病程记录8小时内完成且含病例特点、拟诊讨论、诊疗计划；"
        "主治医师48小时内首次查房；按三级医师查房制度完成上级查房记录并体现指导意见。",
        "severity": "B",
        "score_weight": None,
        "check_dimension": "timeliness",
        "need_confirm": True,
    },
    {
        "rule_code": "ZJ-TPL-03",
        "source": "zhejiang_score",
        "version": "模板v1-待核对",
        "chapter": "【模板】单项否决",
        "title": "【模板待核对】单项否决（丙级病历）情形",
        "content": "【模板条文，需按官方评分表核对】如：病历缺页/重要记录缺失、伪造或篡改病历、"
        "拷贝复制造成性别年龄等关键信息张冠李戴、抢救记录未在6小时内补记、知情同意书缺失或签署违规等，"
        "可能构成单项否决直接定丙级。",
        "severity": "A",
        "score_weight": None,
        "check_dimension": "consistency",
        "need_confirm": True,
    },
    {
        "rule_code": "ZJ-TPL-04",
        "source": "zhejiang_score",
        "version": "模板v1-待核对",
        "chapter": "【模板】知情同意",
        "title": "【模板待核对】知情同意与医患沟通评分",
        "content": "【模板条文，需按官方评分表核对】手术、麻醉、输血、特殊检查/治疗、病危通知等知情同意书"
        "签署时间、签署人、替代签署关系是否合规；医患沟通记录是否完整。",
        "severity": "A",
        "score_weight": None,
        "check_dimension": "consent",
        "need_confirm": True,
    },
    # ============ 四、医院内部质控规则（模板） ============
    {
        "rule_code": "HOS-TPL-01",
        "source": "hospital_internal",
        "version": "院内模板v1",
        "chapter": "【模板】拷贝复制管控",
        "title": "【院内模板】病历拷贝复制一致性核查",
        "content": "【院内规则模板，由质控科替换】禁止直接复制既往病历内容导致本次记录与患者实际情况矛盾，"
        "重点核查：性别/年龄/左右侧/手术名称/过敏史/诊断在不同文书间是否一致。",
        "severity": "B",
        "check_dimension": "consistency",
        "need_confirm": True,
    },
    {
        "rule_code": "HOS-TPL-02",
        "source": "hospital_internal",
        "version": "院内模板v1",
        "chapter": "【模板】异常结果闭环",
        "title": "【院内模板】检验检查异常结果分析要求",
        "content": "【院内规则模板，由质控科替换】重要检验、检查异常结果应在病程记录中有分析、复查或处置记录，"
        "形成“异常—判断—处置—复查”闭环；出院记录诊断应与检验检查、手术记录相互印证。",
        "severity": "C",
        "check_dimension": "consistency",
        "need_confirm": True,
    },
]
