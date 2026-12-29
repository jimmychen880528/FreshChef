"""Business-rule violations of the inventory context."""
from ...kernel.errors import DomainError


class BatchNotFound(DomainError):
    status = 404
    code = "NOT_FOUND"

    def __init__(self):
        super().__init__("資源不存在或不可存取")


class DepletedCannotRestock(DomainError):
    """A depleted batch never returns to remaining; a new batch must be added instead."""

    def __init__(self):
        super().__init__("已用完不可恢復有剩餘，請新增食材")


class EstimateOutOfRange(DomainError):
    def __init__(self):
        super().__init__("估算日期超出範圍")


class UnknownCatalogEntry(DomainError):
    def __init__(self):
        super().__init__("catalog_id 不存在")


class UnknownOrInactiveCategory(DomainError):
    def __init__(self):
        super().__init__("分類不存在或已停用")
