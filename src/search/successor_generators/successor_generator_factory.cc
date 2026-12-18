
#include "successor_generator_factory.h"

#include "generic_negation_join_successor_generator.h"

#include "../database/table.h"

#include <iostream>

#include "../utils/system.h"
#include "../utils/string_utils.h"

SuccessorGenerator *
SuccessorGeneratorFactory::create(const std::string &method, unsigned seed, Task &task)
{
    std::cout << "Creating successor generator factory..." << std::endl;
    if (utils::iequals(method, "join")) {
        return new GenericNegationJoinSuccessorGenerator(task);
    }
    else {
        std::cerr << "Invalid successor generator method \"" << method << "\"" << std::endl;
        utils::exit_with(utils::ExitCode::SEARCH_INPUT_ERROR);
    }
}
