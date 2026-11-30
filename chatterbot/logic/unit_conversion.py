from typing import TYPE_CHECKING

from chatterbot.logic import LogicAdapter
from chatterbot.conversation import Statement
from chatterbot.exceptions import OptionalDependencyImportError
from chatterbot import languages
from chatterbot import parsing
from chatterbot.logic.mcp_tools import MCPToolAdapter
from mathparse import mathparse
import re

if TYPE_CHECKING:
    from chatterbot.chatterbot import ChatBot


class UnitConversion(LogicAdapter, MCPToolAdapter):
    """
    The UnitConversion logic adapter parse inputs to convert values
    between several metric units.

    For example:
        User: 'How many meters are in one kilometer?'
        Bot: '1000.0'

    :kwargs:
        * *language* (``object``) --
        The language is set to ``chatterbot.languages.ENG`` for English by default.
    """

    def __init__(self, chatbot: 'ChatBot', **kwargs):
        super().__init__(chatbot, **kwargs)
        try:
            from pint import UnitRegistry
        except ImportError:
            message = (
                'Unable to import "pint".\n'
                'Please install "pint" before using the UnitConversion logic adapter:\n'
                'pip install pint'
            )
            raise OptionalDependencyImportError(message)

        self.language = kwargs.get('language', languages.ENG)
        self.cache = {}
        self.patterns = [
            (
                re.compile(r'''
                   (([Hh]ow\s+many)\s+
                   (?P<target>\S+)\s+ # meter, celsius, hours
                   ((are)*\s*in)\s+
                   (?P<number>([+-]?\d+(?:\.\d+)?)|(a|an)|(%s[-\s]?)+)\s+
                   (?P<from>\S+)\s*) # meter, celsius, hours
                   ''' % (parsing.numbers),
                    (re.VERBOSE | re.IGNORECASE)
                ),
                lambda m: self.handle_matches(m)
            ),
            (
                re.compile(r'''
                   ((?P<number>([+-]?\d+(?:\.\d+)?)|(%s[-\s]?)+)\s+
                   (?P<from>\S+)\s+ # meter, celsius, hours
                   (to)\s+
                   (?P<target>\S+)\s*) # meter, celsius, hours
                   ''' % (parsing.numbers),
                    (re.VERBOSE | re.IGNORECASE)
                ),
                lambda m: self.handle_matches(m)
            ),
            (
                re.compile(r'''
                   ((?P<number>([+-]?\d+(?:\.\d+)?)|(a|an)|(%s[-\s]?)+)\s+
                   (?P<from>\S+)\s+ # meter, celsius, hours
                   (is|are)\s+
                   (how\s+many)*\s+
                   (?P<target>\S+)\s*) # meter, celsius, hours
                   ''' % (parsing.numbers),
                    (re.VERBOSE | re.IGNORECASE)
                ),
                lambda m: self.handle_matches(m)
            )
        ]
        self.unit_registry = UnitRegistry()

    def get_unit(self, unit_variations):
        """
        Get the first match unit metric object supported by pint library
        given a variation of unit metric names (Ex:['HOUR', 'hour']).

        :param unit_variations: A list of strings with names of units
        :type unit_variations: str
        """
        for unit in unit_variations:
            try:
                return getattr(self.unit_registry, unit)
            except AttributeError:
                continue
        return None

    def get_unit_candidates(self, unit_name):
        """
        Return every unit pint knows for the spelling as typed, in lower
        case and in upper case. The spelling as typed comes first because
        pint symbols are case sensitive ("MB" is megabyte, "mb" is
        millibarn).
        """
        candidates = []
        for name in (unit_name, unit_name.lower(), unit_name.upper()):
            unit = self.get_unit([name])
            if isinstance(unit, self.unit_registry.Unit) and unit not in candidates:
                candidates.append(unit)
        return candidates

    def get_valid_units(self, from_unit, target_unit):
        """
        Returns the first match `pint.unit.Unit` object for from_unit and
        target_unit strings from a possible variation of metric unit names
        supported by pint library. A pair of units that can be converted
        into each other is preferred over a pair that cannot.

        :param from_unit: source metric unit
        :type from_unit: str

        :param from_unit: target metric unit
        :type from_unit: str
        """
        from_candidates = self.get_unit_candidates(from_unit)
        target_candidates = self.get_unit_candidates(target_unit)

        for from_candidate in from_candidates:
            for target_candidate in target_candidates:
                if from_candidate.is_compatible_with(target_candidate):
                    return from_candidate, target_candidate

        from_unit = self.get_unit([from_unit.lower(), from_unit.upper()])
        target_unit = self.get_unit([target_unit.lower(), target_unit.upper()])
        return from_unit, target_unit

    def handle_matches(self, match):
        """
        Returns a response statement from a matched input statement.

        :param match: It is a valid matched pattern from the input statement
        :type: `_sre.SRE_Match`
        """
        response = Statement(text='')

        # Units are captured as any non-whitespace text, so a question such
        # as "How many meters are in one kilometer?" captures "kilometer?"
        from_parsed = match.group("from").rstrip('?!.,;:')
        target_parsed = match.group("target").rstrip('?!.,;:')
        n_statement = match.group("number")

        if n_statement == 'a' or n_statement == 'an':
            n_statement = '1.0'

        n = mathparse.parse(n_statement, self.language.ISO_639.upper())

        from_parsed, target_parsed = self.get_valid_units(from_parsed, target_parsed)

        if from_parsed is None or target_parsed is None:
            response.confidence = 0.0
        else:
            from_value = self.unit_registry.Quantity(float(n), from_parsed)
            target_value = from_value.to(target_parsed)
            response.confidence = 1.0
            response.text = str(target_value.magnitude)

        return response

    def can_process(self, statement) -> bool:
        response = self.process(statement)
        # Only keep the result needed by the next process call.
        self.cache = {statement.text: response}
        return response.confidence == 1.0

    def process(self, statement: Statement, additional_response_selection_parameters: dict = None) -> Statement:
        response = Statement(text='')
        input_text = statement.text
        try:
            # Use the result cached by the process method if it exists
            if input_text in self.cache:
                response = self.cache[input_text]
                self.cache = {}
                return response

            for pattern, func in self.patterns:
                p = pattern.match(input_text)
                if p is not None:
                    response = func(p)
                    if response.confidence == 1.0:
                        break
        except Exception as e:
            self.chatbot.logger.warning('Error during UnitConversion: {}'.format(str(e)))
            response.confidence = 0.0

        return response

    def get_tool_schema(self):
        """
        Return the MCP tool schema for unit conversion.
        """
        return {
            "name": "convert_units",
            "description": "Convert values between different units of measurement. Supports distance, weight, temperature, time, and other common unit conversions.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Unit conversion query in natural language (e.g., 'How many meters are in 5 kilometers?', '100 fahrenheit to celsius')"
                    }
                },
                "required": ["query"]
            }
        }

    def execute_as_tool(self, **kwargs):
        """
        Execute unit conversion as a tool.

        Args:
            **kwargs: Must contain 'query' parameter

        Returns:
            The conversion result as a string
        """
        query = kwargs.get("query", "")

        if not query:
            return "Error: No conversion query provided"

        try:
            # Create a statement and process it
            input_statement = Statement(text=query)
            response = self.process(input_statement)

            if response.confidence == 1.0:
                return response.text
            else:
                return f"Error: Could not parse unit conversion from '{query}'. Try formats like 'X units to Y units' or 'How many Y in X units?'"

        except Exception as e:
            return f"Error: {str(e)}"
