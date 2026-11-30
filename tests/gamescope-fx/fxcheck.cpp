// Compiles a ReShade .fx like gamescope does (preprocess, parse, SPIR-V codegen; see check.sh)
// errors/warnings (gamescope rejects the effect on any message) plus texture info.
#include "effect_parser.hpp"
#include "effect_preprocessor.hpp"
#include "effect_codegen.hpp"
#include <climits>
#include <cstdio>
#include <fstream>
#include <memory>
int main(int argc, char** argv) {
    if (argc < 2) return 2;
    reshadefx::preprocessor pp;
    pp.add_macro_definition("__RESHADE__", std::to_string(INT_MAX));
    pp.add_macro_definition("__RESHADE_PERFORMANCE_MODE__", "0");
    pp.add_macro_definition("__VENDOR__", "4098");
    pp.add_macro_definition("__DEVICE__", "5173");
    pp.add_macro_definition("__RENDERER__", std::to_string(0x20000));
    pp.add_macro_definition("__APPLICATION__", "0");
    pp.add_macro_definition("BUFFER_WIDTH", "1280");
    pp.add_macro_definition("BUFFER_HEIGHT", "800");
    pp.add_macro_definition("BUFFER_RCP_WIDTH", "(1.0 / BUFFER_WIDTH)");
    pp.add_macro_definition("BUFFER_RCP_HEIGHT", "(1.0 / BUFFER_HEIGHT)");
    pp.add_macro_definition("BUFFER_COLOR_SPACE", "1");
    pp.add_macro_definition("BUFFER_COLOR_BIT_DEPTH", "8");
    pp.add_macro_definition("GAMESCOPE", "1");
    pp.add_macro_definition("GAMESCOPE_SDR_ON_HDR_NITS", "203.000000");
    if (!pp.append_file(argv[1])) { printf("PP-FAIL %s\n", pp.errors().c_str()); return 1; }
    if (!pp.errors().empty()) { printf("PP-MSG %s\n", pp.errors().c_str()); return 1; }
    std::unique_ptr<reshadefx::codegen> cg(reshadefx::create_codegen_spirv(true, true, false, false));
    reshadefx::parser parser;
    parser.parse(pp.output(), cg.get());
    if (!parser.errors().empty()) { printf("PARSE-MSG %s\n", parser.errors().c_str()); return 1; }
    reshadefx::module m;
    cg->write_result(m);
    if (argc > 2) { std::ofstream f(argv[2], std::ios::binary); f.write((const char*)m.code.data(), m.code.size()); }
    for (auto& t : m.textures) printf("TEX %s %ux%u fmt=%d rt=%d\n", t.unique_name.c_str(), t.width, t.height, (int)t.format, (int)t.render_target);
    printf("OK techniques=%zu passes=%zu textures=%zu\n", m.techniques.size(), m.techniques.empty() ? 0 : m.techniques[0].passes.size(), m.textures.size());
    return 0;
}
