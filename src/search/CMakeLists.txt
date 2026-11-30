cmake_minimum_required(VERSION 3.14)
project(search LANGUAGES CXX)


# --- Konclude reasoner (optional) ---
# Off by default until Konclude is supported (see TODO.md); build.py --konclude
# turns it on. Konclude runs in a worker process (konclude_worker, from
# Konclude's Tools/KoncludeWorker/); the search only compiles the client, so it
# links neither libKonclude nor Qt.
option(USE_KONCLUDE "Use the Konclude reasoner (through its worker process)" OFF)

if (USE_KONCLUDE)
    # Default: a Konclude checkout next to this repository (../Konclude
    # relative to the powerlifted checkout), found from this file's location.
    get_filename_component(KONCLUDE_SIBLING_ROOT
        "${CMAKE_CURRENT_SOURCE_DIR}/../../../Konclude" ABSOLUTE)
    set(KONCLUDE_REPO_ROOT "" CACHE PATH
        "Path to a Konclude checkout with a built konclude_worker (Tools/KoncludeWorker/README.md there; default: ${KONCLUDE_SIBLING_ROOT})")
    if (NOT KONCLUDE_REPO_ROOT)
        if (NOT EXISTS "${KONCLUDE_SIBLING_ROOT}/Tools/KoncludeWorker")
            message(FATAL_ERROR "USE_KONCLUDE is ON but there is no Konclude checkout at "
                                "${KONCLUDE_SIBLING_ROOT} (set -DKONCLUDE_REPO_ROOT=..., "
                                "or build without Konclude)")
        endif()
        set(KONCLUDE_REPO_ROOT "${KONCLUDE_SIBLING_ROOT}")
    endif()
    message(STATUS "Konclude checkout: ${KONCLUDE_REPO_ROOT}")
    set(KONCLUDE_WORKER_DIR "${KONCLUDE_REPO_ROOT}/Tools/KoncludeWorker")
    # Empty: the checkout's, so it follows KONCLUDE_REPO_ROOT.
    set(KONCLUDE_WORKER "" CACHE FILEPATH
        "The konclude_worker executable (default for KoncludeStateReasoner; default: KONCLUDE_REPO_ROOT/konclude_worker)")
    if (NOT KONCLUDE_WORKER)
        set(KONCLUDE_WORKER "${KONCLUDE_REPO_ROOT}/konclude_worker")
    endif()
    if (NOT EXISTS "${KONCLUDE_WORKER}")
        message(FATAL_ERROR "USE_KONCLUDE is ON but ${KONCLUDE_WORKER} doesn't exist "
                            "(build it with Tools/KoncludeWorker/build.sh in ${KONCLUDE_REPO_ROOT}, "
                            "set -DKONCLUDE_REPO_ROOT=..., or build without Konclude)")
    endif()
    message(STATUS "Konclude worker: ${KONCLUDE_WORKER}")
endif()

# --- ccache support ---

find_program(CCACHE_PROGRAM ccache)
if (CCACHE_PROGRAM)
    message(STATUS "Found ccache: ${CCACHE_PROGRAM}")
    set(CMAKE_CXX_COMPILER_LAUNCHER "${CCACHE_PROGRAM}")
endif()

# --- Source files ---

set(CORE_SOURCES
        action.cc
        action_schema.cc
        axiom_schema.cc
        conditional_effect.cc
        hash_structures.cc
        plan_manager.cc
        predicate.cc
        search_statistics.cc
        task.cc
        utils.cc)

set(DATABASE_SOURCES
        axiom_evaluator.cc
        database/hash_join.cc
        database/hash_semi_join.cc
        database/project.cc
        database/table.cc
        database/utils.cc
        database/query.cc)

set(DATALOG_SOURCES
        datalog/datalog.cc
        datalog/datalog_atom.cc
        datalog/datalog_fact.cc
        datalog/object.cc
        datalog/grounder/weighted_grounder.cc
        datalog/rule_matcher.cc
        datalog/rules/rule_base.cc
        datalog/rules/rule_body_base.cc
        datalog/rules/disjunctive_existential_rule.cc
        datalog/disjunctive_existential_program.cc
        datalog/transformations/shared.cc
        datalog/transformations/greedy_join.cc
        datalog/grounder/c_chase.cc)

set(HEURISTIC_SOURCES
        heuristics/add_heuristic.cc
        heuristics/ff_heuristic.cc
        heuristics/goalcount.cc
        heuristics/heuristic_factory.cc
        heuristics/hmax_heuristic.cc
        heuristics/rff_heuristic.cc
        heuristics/utils.cc)

set(NOVELTY_SOURCES
        novelty/standard_novelty.cc)

set(SEARCH_ENGINE_SOURCES
        search_engines/alternated_bfws.cc
        search_engines/astar_search.cc
        search_engines/best_first_width_search.cc
        search_engines/breadth_first_search.cc
        search_engines/dual_queue_bfws.cc
        search_engines/greedy_best_first_search.cc
        search_engines/lazy_search.cc
        search_engines/nodes.cc
        search_engines/search.cc
        search_engines/search_factory.cc
        search_engines/search_space.cc
        search_engines/utils.cc)

set(STATE_SOURCES
        states/sparse_states.cc
        states/state.cc)

set(SUCCESSOR_GENERATOR_SOURCES
        successor_generators/clique_bron_kerbosch.cc
        successor_generators/clique_help_functions.cc
        successor_generators/clique_successor_generator.cc
        successor_generators/clique_successor_generator_apply.cc
        successor_generators/full_reducer_successor_generator.cc
        successor_generators/generic_join_successor.cc
        successor_generators/generic_negation_join_successor_generator.cc
        successor_generators/ordered_join_successor.cc
        successor_generators/random_successor.cc
        successor_generators/successor_generator_factory.cc
        successor_generators/yannakakis.cc)

set(KONCLUDE_SOURCES
        konclude/state_reasoner.cc)

set(UTIL_SOURCES
        utils/logging.cc
        utils/system.cc
        utils/system_unix.cc
        utils/system_windows.cc
        utils/timer.cc
        algorithms/kpkc.cc)

add_executable(search
        main.cc
        parser.cc
        ${CORE_SOURCES}
        ${DATABASE_SOURCES}
        ${DATALOG_SOURCES}
        ${HEURISTIC_SOURCES}
        ${NOVELTY_SOURCES}
        ${SEARCH_ENGINE_SOURCES}
        ${STATE_SOURCES}
        ${SUCCESSOR_GENERATOR_SOURCES}
        ${UTIL_SOURCES})

add_executable(datalog_test
        datalog/datalog_test.cc
        ${CORE_SOURCES}
        ${DATALOG_SOURCES}
        ${UTIL_SOURCES})

add_executable(c_chase_test
        datalog/c_chase_test.cc
        ${CORE_SOURCES}
        ${DATALOG_SOURCES}
        ${UTIL_SOURCES})

# --- Compiler settings ---

add_library(project_options INTERFACE)

target_compile_features(project_options INTERFACE cxx_std_17)
set_target_properties(search datalog_test c_chase_test PROPERTIES
        CXX_STANDARD_REQUIRED ON
        CXX_EXTENSIONS OFF)

target_compile_options(project_options INTERFACE
        -Wall
        -Wnon-virtual-dtor)

if (APPLE AND CMAKE_CXX_COMPILER_ID MATCHES "Clang")
    message(STATUS "Applying macOS/Clang-specific compiler options")
    target_compile_options(project_options INTERFACE
            -Wno-deprecated-declarations
            -Wno-deprecated-builtins
            -Wno-vla)
endif()

target_link_libraries(search PRIVATE project_options)
target_link_libraries(datalog_test PRIVATE project_options)
target_link_libraries(c_chase_test PRIVATE project_options)
if (USE_KONCLUDE)
    # The worker client and the state reasoner, shared by search and
    # konclude_test.
    add_library(konclude_client STATIC
            "${KONCLUDE_WORKER_DIR}/konclude_worker_client.cpp"
            ${KONCLUDE_SOURCES})
    target_include_directories(konclude_client PUBLIC
            "${KONCLUDE_REPO_ROOT}/Source/Control/Interface/Embedded"
            "${KONCLUDE_WORKER_DIR}")
    target_compile_definitions(konclude_client PUBLIC
            POWERLIFTED_USE_KONCLUDE
            KONCLUDE_WORKER_PATH="${KONCLUDE_WORKER}")
    target_link_libraries(konclude_client PRIVATE project_options)
    target_link_libraries(search PRIVATE konclude_client)

    # Runs KoncludeStateReasoner on the team task (dev/test-konclude.py).
    add_executable(konclude_test
            konclude/konclude_test.cc
            parser.cc
            ${CORE_SOURCES}
            ${DATALOG_SOURCES}
            ${STATE_SOURCES}
            ${UTIL_SOURCES})
    set_target_properties(konclude_test PROPERTIES
            CXX_STANDARD_REQUIRED ON
            CXX_EXTENSIONS OFF)
    target_link_libraries(konclude_test PRIVATE project_options konclude_client)
endif()


# --- Build-type specific flags ---

target_compile_options(search PRIVATE
        $<$<CONFIG:Release>:-O3 -g -DNDEBUG -fomit-frame-pointer -Werror>
        $<$<CONFIG:Debug>:-O0 $<$<NOT:$<PLATFORM_ID:Darwin>>:-pg> -fsanitize=address,undefined -fno-omit-frame-pointer>)

target_link_options(search PRIVATE
        $<$<CONFIG:Debug>: $<$<NOT:$<PLATFORM_ID:Darwin>>:-pg> -fsanitize=address,undefined>)
