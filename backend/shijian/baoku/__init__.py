"""实践包注册表。新增学科主要是写一个实践包模块，引擎与页面无需改动。"""
from . import dianshang, dianshang_v2, dianshang_v3, kafei, paimai, zhangwu

PACKAGES = {module.PACKAGE.id: module.PACKAGE
            for module in (dianshang, dianshang_v2, dianshang_v3, kafei, zhangwu, paimai)}

# 已有作答仍使用其原有规则。此目录决定可开始或布置的新实验。
CURRENT_ECOMMERCE = dianshang_v3.PACKAGE.id
AVAILABLE_PACKAGES = {CURRENT_ECOMMERCE: dianshang_v3.PACKAGE}
LEGACY_ECOMMERCE = (dianshang.PACKAGE.id, dianshang_v2.PACKAGE.id)
