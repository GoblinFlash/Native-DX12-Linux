"""Allocate and map the arena that ChannelObjects uses to prepare a channel.

ArenaSession acquires the RM identity tree, allocates memory and maps it
for CPU and GPU access. The tree and arena share a resource list so cleanup
can follow the acquisition order in reverse. Other layers handle uploads,
channel group and channel creation, scheduling and publication.

Tests with injected system calls cannot establish driver acceptance of the
mapping profile. No legacy allocation helper or vendor implementation is used.
"""
from dataclasses import dataclass
from replacement_inputs import arena as A
from rm_channel import IdentityTree
from mapping_protocol import Backing, MapSpec, Mappings


@dataclass(frozen=True)
class ArenaConfig:
    base: int
    size: int
    budget: int
    memory_class: int
    layout_bytes: int

    def validate(self, abi):
        A.require(all(type(x) is int for x in vars(self).values()), 'RESOURCE_CONFIG_TYPE')
        A.require(self.base > 0 and self.base % A.PAGE == 0 and self.size > 0
                  and self.size % A.PAGE == 0 and self.base + self.size <= 1 << 40,
                  'RESOURCE_CONFIG_SPAN')
        A.require(self.size <= self.budget <= 64 * A.MIB and 0 <= self.layout_bytes <= self.size,
                  'RESOURCE_CONFIG_BUDGET')
        A.require(self.memory_class in (abi.const('NV01_MEMORY_SYSTEM'), abi.const('NV01_MEMORY_LOCAL_USER')),
                  'RESOURCE_CONFIG_CLASS')


@dataclass(frozen=True)
class ArenaBinding:
    client: int
    device: int
    subdevice: int
    vaspace: int
    memory: int
    gpu_uuid: bytes
    cpu_base: int
    gpu_base: int
    size: int


class ArenaSession:
    """Own a fresh identity tree and its backend for one attempt.

    The caller must not use the tree, backend or allocator independently.
    The ownership check catches accidental reuse in this process but
    cannot protect against hostile code.

    The enclosing process must confirm that teardown is safe and request it
    explicitly. No destructor or context manager releases resources. If an
    operation's effects are unknown, its parent resources stay live.
    """
    def __init__(self, tree, config):
        A.require(type(tree) is IdentityTree and tree.phase == 'NEW', 'RESOURCE_TREE_FRESH')
        A.require(type(config) is ArenaConfig, 'RESOURCE_CONFIG_TYPE')
        config.validate(tree.abi)
        A.require(getattr(tree, '_resource_session', None) is None, 'RESOURCE_OWNER_EXISTS')
        self._tree, self._arena, self.config = tree, None, config
        self._mappings, self._cpu_mapping = None, None
        self.phase, self.failure, self._binding = 'NEW', None, None
        tree._resource_session = self

    def _owned(self):
        tree = self._tree
        A.require(tree._resource_session is self and tree.owners is tree.backend.owners,
                  'RESOURCE_OWNER_BINDING')
        if self._arena is not None:
            A.require(self._arena.owners is tree.owners, 'RESOURCE_ARENA_LEDGER')
        if self._mappings is not None:
            self._mappings._owned()

    def _map_arena(self, handles):
        arena, cfg, tree = self._arena, self.config, self._tree
        size = arena.observed['arena_size']
        A.require(cfg.base + size <= 1 << 40, 'RESOURCE_RETURNED_SPAN')
        # The full allocation must fit in the GPU address space, even if RM
        # returned more memory than requested.
        A.contains(cfg.base, size, arena.observed['va_base'], arena.observed['va_size'])
        owner = tree.owners[-1]
        A.require(owner.label == 'memory' and owner.state == A.CERTAIN
                  and owner.returned == handles.memory, 'RESOURCE_MEMORY_OWNER')
        location = A.field_value(arena.observed['attr'], tree.abi.const('NVOS32_ATTR_LOCATION_SHIFT'),
                                 tree.abi.const('NVOS32_ATTR_LOCATION_MASK'))
        self._mappings = Mappings(tree)
        backing = Backing(owner, owner.returned, cfg.memory_class, size, location)
        self._cpu_mapping = self._mappings.create(MapSpec('arena', 'sysmem', cfg.base, size), backing)
        binding = self._mappings.validate_binding(self._cpu_mapping)
        A.require((binding.cpu_base, binding.length) == (cfg.base, size), 'RESOURCE_MAPPING_BINDING')
        arena.observed['cpu_base'] = binding.cpu_base

    def open_arena(self):
        A.require(self.phase == 'NEW', 'RESOURCE_CLOSED')
        self.phase = 'ACQUIRING'
        try:
            self._owned()
            tree, cfg = self._tree, self.config
            handles, instances = tree.acquire()
            # IdentityTree already initialized UVM. Arena.build() would
            # attempt a second initialization, which the backend rejects.
            # Run the remaining steps explicitly and use the shared
            # mapping protocol for CPU mappings.
            A.require(tree.identity() == (handles, instances), 'RESOURCE_IDENTITY')
            request = A.ArenaRequest(
                h_client=handles.client, h_device=handles.device, h_subdevice=handles.subdevice,
                gpu_uuid=tree.uuid, rm_ctrl_fd=tree.backend.fds['ctl'],
                memory_class=cfg.memory_class, size=cfg.size, base=cfg.base,
                h_vas=handles.vas, h_memory=handles.memory,
                budget=cfg.budget, layout_bytes=cfg.layout_bytes)
            arena = A.Arena(request, tree.backend, tree.abi)
            # Share the list before the first acquisition so a failure
            # cannot leave the tree unaware of resources to release.
            arena.owners = tree.owners
            self._arena = arena
            self._owned()
            for operation in (arena.uvm_register_gpu, arena.create_vaspace, arena.uvm_register_vaspace,
                              arena.allocate):
                self._owned()
                operation()
                if operation == arena.allocate:
                    A.require(cfg.base + arena.observed['arena_size'] <= 1 << 40, 'RESOURCE_RETURNED_SPAN')
            self._map_arena(handles)
            for operation in (arena.external_range, arena.map_gpu):
                self._owned()
                operation()
            size = arena.observed['arena_size']
            # The entire mapped range must fit below the 40-bit limit.
            A.require(cfg.base + size <= 1 << 40, 'RESOURCE_RETURNED_SPAN')
            self._binding = ArenaBinding(handles.client, handles.device, handles.subdevice,
                                         handles.vas, handles.memory, tree.uuid,
                                         arena.observed['cpu_base'], arena.observed['gpu_base'], size)
            self.phase = 'ARENA_READY'
            return self.binding()
        except BaseException as exc:
            self.phase = 'FAILED'
            self.failure = {'type': type(exc).__name__, 'reason': str(exc)}
            # Includes KeyboardInterrupt/SystemExit, beyond Arena._run's
            # Exception handler. Every pending acquisition becomes uncertain.
            self._tree._failed(exc)
            if self._arena is not None:
                self._arena._fail('RESOURCE_FAILED', self.failure)
            raise

    def binding(self):
        A.require(self.phase == 'ARENA_READY', 'RESOURCE_BINDING_UNAVAILABLE')
        self._owned()
        A.require(self._tree.backend.phase == 'ACTIVE' and self._arena.phase == A.OPEN
                  and all(o.state == A.CERTAIN for o in self._tree.owners), 'RESOURCE_NOT_READY')
        self._mappings.validate_binding(self._cpu_mapping)
        return self._binding

    def teardown(self, safe_state):
        A.require(safe_state is True, 'RESOURCE_TEARDOWN_UNSAFE')
        A.require(self.phase in ('FAILED', 'ARENA_READY'), 'RESOURCE_CLOSED')
        self.phase = 'CLOSING'
        try:
            self._owned()
            # The tree releases mappings and backing memory together.
            # Unmapping a range here too would release it twice.
            self._tree.teardown(True)
            if self._arena is not None:
                self._arena.phase = A.TORN
            self.phase = 'CLOSED'
        except BaseException:
            self.phase = 'TERMINAL'
            if self._arena is not None:
                self._arena.phase = A.TERMINAL
            raise
