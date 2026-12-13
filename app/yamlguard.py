"""yaml.safe_load with a budget, for YAML that users (or third-party subscriptions) supply.

safe_load is safe from code execution but not from size: an anchor can be referenced many
times, and anchors can reference anchors, so a few hundred bytes describe a structure with
billions of elements ("billion laughs"). PyYAML keeps aliases as shared references, so the
load itself stays small; the blow-up happens later, when json.dumps / str() / a client walks
the result as a tree. Plain size is a problem too: pure-Python PyYAML needs hundreds of bytes
per node, so a few MB of tiny scalars costs well over a GB.

This loader counts every node as it is composed, charging an alias the full size of what it
points at, and stops as soon as the expanded document passes the limits. Recursive anchors
(an alias inside its own anchor) are refused, as is nesting deeper than max_depth.
"""
import yaml

MAX_NODES = 200_000      # expanded scalars + mappings + sequences
MAX_CHARS = 8_000_000    # expanded characters in scalars
MAX_DEPTH = 64


class YAMLTooLarge(ValueError):
    """The document is (or expands to something) too big or too deep to load safely."""


class _GuardedLoader(yaml.SafeLoader):
    def __init__(self, stream, max_nodes, max_chars, max_depth):
        super().__init__(stream)
        self._max_nodes, self._max_chars, self._max_depth = max_nodes, max_chars, max_depth
        self._nodes = self._chars = self._depth = 0
        self._sizes = {}  # id(finished node) -> (nodes, chars) it expands to

    def _charge(self, nodes, chars):
        self._nodes += nodes
        self._chars += chars
        if self._nodes > self._max_nodes:
            raise YAMLTooLarge(f"内容展开后超过 {self._max_nodes} 个元素（可能是锚点/别名反复引用）")
        if self._chars > self._max_chars:
            raise YAMLTooLarge(f"内容展开后超过 {self._max_chars} 个字符（可能是锚点/别名反复引用）")

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            node = self.anchors.get(self.peek_event().anchor)
            if node is not None:  # an unknown anchor is left to PyYAML, which raises ComposerError
                size = self._sizes.get(id(node))
                if size is None:  # anchor not finished yet: the alias sits inside its own anchor
                    raise YAMLTooLarge("内容里有引用自身的锚点（循环引用）")
                self._charge(*size)
            return super().compose_node(parent, index)
        self._depth += 1
        if self._depth > self._max_depth:
            raise YAMLTooLarge(f"内容嵌套超过 {self._max_depth} 层")
        before = (self._nodes, self._chars)
        event = self.peek_event()
        self._charge(1, len(event.value) if isinstance(event, yaml.ScalarEvent) else 0)
        node = super().compose_node(parent, index)  # children charge themselves through this method
        self._sizes[id(node)] = (self._nodes - before[0], self._chars - before[1])
        self._depth -= 1
        return node


def safe_load(text, max_nodes=MAX_NODES, max_chars=MAX_CHARS, max_depth=MAX_DEPTH):
    """Like yaml.safe_load, but raises YAMLTooLarge instead of exhausting memory."""
    loader = _GuardedLoader(text, max_nodes, max_chars, max_depth)
    try:
        return loader.get_single_data()
    except RecursionError:
        raise YAMLTooLarge("内容嵌套过深") from None
    finally:
        loader.dispose()
