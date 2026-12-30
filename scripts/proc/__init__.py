"""The plugin's procedural generators (design: examples/nether_castle/DESIGN.md
section 8). Import with scripts on sys.path: `from proc import kit, maze, connect`.

    kit      shell blueprints + slots + room variants + mob themes -> datapack folder and fixed-byte zip, with the checks
    connect  wall, fence, pane, bars, stair and wire connection states baked into a model (T6)
    maze     seeded mazes with fixed openings and the BFS proof
    vox      shape primitives
Nothing is imported here: each module loads only what it needs.
"""
