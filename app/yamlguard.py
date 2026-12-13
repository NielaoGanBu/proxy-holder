"""yaml.safe_load with a budget, for YAML that users (or third-party subscriptions) supply.

safe_load is safe from code execution but not from size: an anchor can be referenced many
times, and anchors can reference anchors, so a few hundred bytes describe a structure with
billions of elements ("billion laughs"). PyYAML keeps aliases as shared references, so the
load itself stays small; the blow-up happens later, when json.dumps / str() / a client walks
the result as a tree. Plain size is a problem too: pure-Python PyYAML needs hundreds of bytes
per node, so a few MB of tiny scalars costs well over a GB.

This loader counts every node as it is composed, charging an alias the full size of what it
points at (and each node the length of its resolved tag, which a %TAG prefix can make long),
and stops as soon as the expanded document passes the limits. Recursive anchors are refused,
as is nesting deeper than max_depth, counting nesting that aliases add. Integers longer than
MAX_INT_DIGITS and mappings with many non-string keys are refused too: PyYAML builds those in
quadratic time (base-60 ints, colliding hashes), which would freeze the server.
"""
import yaml

MAX_NODES = 200_000      # expanded scalars + mappings + sequences
MAX_CHARS = 8_000_000    # expanded characters in scalars and tags
MAX_DEPTH = 64
MAX_INT_DIGITS = 100
MAX_NONSTR_KEYS = 1_000  # per mapping


class YAMLTooLarge(ValueError):
    """The document is (or expands to something) too big or too deep to load safely."""


class _GuardedLoader(yaml.SafeLoader):
    def __init__(self, stream, max_nodes, max_chars, max_depth):
        super().__init__(stream)
        self._max_nodes, self._max_chars, self._max_depth = max_nodes, max_chars, max_depth
        self._nodes = self._chars = self._depth = self._height = 0
        self._sizes = {}  # anchor -> (nodes, chars, height) of the finished anchored node

    def _charge(self, nodes, chars):
        self._nodes += nodes
        self._chars += chars
        if self._nodes > self._max_nodes:
            raise YAMLTooLarge(f"内容展开后超过 {self._max_nodes} 个元素，节点或规则太多，或锚点/别名反复引用")
        if self._chars > self._max_chars:
            raise YAMLTooLarge(f"内容展开后超过 {self._max_chars} 个字符，内容太长，或锚点/别名反复引用")

    def _reach(self, depth):
        if depth > self._max_depth:
            raise YAMLTooLarge(f"内容嵌套超过 {self._max_depth} 层")
        self._height = max(self._height, depth)

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            anchor = self.peek_event().anchor
            if anchor in self.anchors:  # an unknown anchor is left to PyYAML, which raises ComposerError
                size = self._sizes.get(anchor)
                if size is None:  # anchor not finished yet: the alias sits inside its own anchor
                    raise YAMLTooLarge("内容里有引用自身的锚点（循环引用）")
                nodes, chars, height = size
                self._reach(self._depth + height)
                self._charge(nodes, chars)
            return super().compose_node(parent, index)
        self._depth += 1
        self._reach(self._depth)
        event = self.peek_event()
        anchor = event.anchor
        before = (self._nodes, self._chars, self._height)
        self._height = self._depth
        own = len(event.tag or "") + (len(event.value) if isinstance(event, yaml.ScalarEvent) else 0)
        self._charge(1, own)
        node = super().compose_node(parent, index)  # children charge themselves through this method
        own_height = self._height - self._depth + 1
        if anchor is not None:  # PyYAML refuses a second anchor of the same name, so this never overwrites
            self._sizes[anchor] = (self._nodes - before[0], self._chars - before[1], own_height)
        self._height = max(before[2], self._height)
        self._depth -= 1
        return node

    def construct_yaml_int(self, node):
        if len(node.value) > MAX_INT_DIGITS:
            raise YAMLTooLarge(f"整数超过 {MAX_INT_DIGITS} 位")
        return super().construct_yaml_int(node)

    def construct_mapping(self, node, deep=False):
        if isinstance(node, yaml.MappingNode):
            self.flatten_mapping(node)  # count keys that merge keys (<<) bring in too; repeating it is a no-op
            odd = sum(1 for k, _ in node.value if not (isinstance(k, yaml.ScalarNode) and k.tag == "tag:yaml.org,2002:str"))
            if odd > MAX_NONSTR_KEYS:
                raise YAMLTooLarge(f"一个键值对里超过 {MAX_NONSTR_KEYS} 个非文字的键")
        return super().construct_mapping(node, deep=deep)


_GuardedLoader.add_constructor("tag:yaml.org,2002:int", _GuardedLoader.construct_yaml_int)


def safe_load(text, max_nodes=MAX_NODES, max_chars=MAX_CHARS, max_depth=MAX_DEPTH):
    """Like yaml.safe_load, but raises YAMLTooLarge instead of exhausting memory or CPU."""
    loader = _GuardedLoader(text, max_nodes, max_chars, max_depth)
    try:
        return loader.get_single_data()
    except RecursionError:
        raise YAMLTooLarge("内容嵌套过深") from None
    finally:
        loader.dispose()
