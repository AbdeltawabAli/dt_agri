import bpy

# 1) Clear the scene
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)


def material(name, color):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = (*color, 1)
    for node in mat.node_tree.nodes:
        if node.type == "BSDF_PRINCIPLED":
            node.inputs["Base Color"].default_value = (*color, 1)
    return mat


def box(name, location, size, mat):
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.scale = size
    obj.data.materials.append(mat)
    return obj


floor = material("FloorMat", (0.35, 0.35, 0.33))
soil = material("SoilMat", (0.18, 0.08, 0.03))    # later: changes with moisture
metal = material("MetalMat", (0.6, 0.65, 0.7))
leaf = material("LeafMat", (0.05, 0.35, 0.05))    # later: changes with plant health

# 2) Floor and soil bed
box("Floor", (0, 0, -0.1), (10, 8, 0.2), floor)
box("Soil", (0, 0, 0.2), (7, 5, 0.4), soil)

# 3) Greenhouse frame
for x in (-4.5, 4.5):
    for y in (-3.5, 3.5):
        box("Post", (x, y, 1.5), (0.15, 0.15, 3), metal)
    box("BeamSide", (x, 0, 3), (0.15, 7.15, 0.15), metal)
for y in (-3.5, 3.5):
    box("BeamFront", (0, y, 3), (9.15, 0.15, 0.15), metal)

# 4) Plants: 3 rows x 5 plants
for i in range(5):
    for j in range(3):
        x, y = -2.8 + i * 1.4, -1.6 + j * 1.6
        box(f"Stem_{i}_{j}", (x, y, 0.7), (0.08, 0.08, 0.6), leaf)
        bpy.ops.mesh.primitive_ico_sphere_add(
            subdivisions=2, radius=0.35, location=(x, y, 1.15))
        top = bpy.context.object
        top.name = f"Plant_{i}_{j}"
        top.data.materials.append(leaf)

print("Greenhouse base is ready")
