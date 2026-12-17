# -*- coding: utf-8 -*-
import unittest
import copy
import datetime
from unittest import mock
from hotxlfp import Parser, formulas
from hotxlfp.formulas import error, utils


class TestLookupAndReference(unittest.TestCase):

    def test_flatten_expands_nested_cells_into_a_padded_grid(self):
        p = Parser()
        p.set_function('DATA', lambda: ((1, 2), (3, 4)))
        na = error.NOT_AVAILABLE
        for expression, expected in (
            ('FLATTEN({1,2;3,4})', [[1, 2], [3, 4]]),
            ('FLATTEN({{1,2,3};{4,5}})', [[1, 2, 3], [4, 5, na]]),
            ('FLATTEN({{1,2,3};{4,5}},0)', [[1, 2, 3], [4, 5, 0]]),
            ('FLATTEN({{1,2;3,4},5;6,{7;8}},0)',
             [[1, 2, 5], [3, 4, 0], [6, 0, 7], [0, 0, 8]]),
            ('FLATTEN({DATA();{5}},"")', [[1, 2], [3, 4], [5, '']]),
            ('FLATTEN({{1,NULL,#N/A};{2}},0)', [[1, None, na], [2, 0, 0]]),
            ('IFNA(FLATTEN({{1,2};{3}}),99)', [[1, 2], [3, 99]]),
            ('FLATTEN({{1,2};{3}},#DIV/0!)', [[1, 2], [3, error.DIV_ZERO]]),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), {'result': expected, 'error': None})

    def test_flatten_respects_levels_and_validates_options(self):
        p = Parser().set_function('EMPTY', lambda: [])
        for expression, expected in (
            ('FLATTEN({{{1,2},3}})', {'result': [[[[1, 2]], 3]], 'error': None}),
            ('FLATTEN({{{1,2},3}},,0)', {'result': [[1, 2, 3]], 'error': None}),
            ('FLATTEN({{{1,2},3}},,9)', {'result': [[1, 2, 3]], 'error': None}),
            ('FLATTEN(7)', {'result': [[7]], 'error': None}),
            ('FLATTEN(EMPTY())', {'result': None, 'error': '#CALC!'}),
            ('FLATTEN({1},,-1)', {'result': None, 'error': '#VALUE!'}),
            ('FLATTEN({1},,{1,2})', {'result': None, 'error': '#VALUE!'}),
            ('FLATTEN({1},,#DIV/0!)', {'result': None, 'error': '#DIV/0!'}),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), expected)

    def test_stack_appends_arrays_without_repeating_short_inputs(self):
        p = Parser()
        p.set_function('COLUMN', lambda: (1, 2))
        p.on('callRangeValue', lambda start, end, set_value: set_value([[7], [None], ['']]))
        na = error.NOT_AVAILABLE
        for expression, expected in (
            ('VSTACK({1,2},{3;4})', [[1, 2], [3, na], [4, na]]),
            ('HSTACK(COLUMN(),{3,4})', [[1, 3, 4], [2, na, na]]),
            ('VSTACK(A1:A3,8,9)', [[7], [0], [''], [8], [9]]),
            ('HSTACK(A1:A3,8,9)', [[7, 8, 9], [0, na, na], ['', na, na]]),
            ('VSTACK(COLUMN())', [[1], [2]]), ('HSTACK(5)', [[5]]),
            ('FLATTEN(VSTACK({{1,2}},{{3,4}}))', [[1, 2], [3, 4]]),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), {'result': expected, 'error': None})

    def test_stack_distinguishes_input_errors_from_cell_errors(self):
        p = Parser()
        p.set_function('EMPTY', lambda: [])
        p.set_function('RAGGED', lambda: [[1, 2], [3]])
        for expression, expected in (
            ('VSTACK({1,2},#N/A)', {'result': None, 'error': '#N/A'}),
            ('HSTACK({1;2},#DIV/0!)', {'result': None, 'error': '#DIV/0!'}),
            ('HSTACK({1;2},{#DIV/0!;7})', {'result': [[1, error.DIV_ZERO], [2, 7]], 'error': None}),
            ('IFNA(VSTACK({1,2},{3}),99)', {'result': [[1, 2], [3, 99]], 'error': None}),
            ('IFERROR(HSTACK({1;2},{3,4}),99)', {'result': [[1, 3, 4], [2, 99, 99]], 'error': None}),
            ('VSTACK(RAGGED(),1)', {'result': None, 'error': '#VALUE!'}),
            ('HSTACK(EMPTY(),1)', {'result': None, 'error': '#CALC!'}),
            ('VSTACK()', {'result': None, 'error': '#VALUE!'}),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), expected)

    def test_scan_array_reads_values_lazily(self):
        data = [[1, None], [2, error.NOT_AVAILABLE]]
        values = utils.scan_array(data, ignore=3)
        self.assertIs(iter(values), values)
        data[0][0] = 3
        self.assertEqual(list(values), [3, 2])
        self.assertEqual(list(values), [])

    def test_to_vectors_preserve_shape_and_scan_order(self):
        p = Parser()
        for source, ordered, by_column in (
            ('{1,2;3,4}', [1, 2, 3, 4], [1, 3, 2, 4]),
            ('{1,2,3}', [1, 2, 3], [1, 2, 3]),
            ('{1;2;3}', [1, 2, 3], [1, 2, 3]),
            ('7', [7], [7]), ('{1.5,2.5}', [1.5, 2.5], [1.5, 2.5]),
            ('{SUM(1,2),ABS(-4)}', [3, 4], [3, 4]),
        ):
            for name in ('TOCOL', 'TOROW'):
                for suffix, values in (('', ordered), (',0,FALSE()', ordered), (',0,TRUE()', by_column)):
                    expected = [[value] for value in values] if name == 'TOCOL' else [values]
                    expression = name + '(' + source + suffix + ')'
                    with self.subTest(expression=expression):
                        self.assertEqual(p.parse(expression), {'result': expected, 'error': None})
        self.assertTrue(all(formulas.is_supported(name) for name in ('TOCOL', 'TOROW', 'UNIQUE')))

    def test_to_vectors_ignore_blanks_and_errors_without_coercing_other_values(self):
        p = Parser()
        data = [[1, None, ''], [0, False, error.NOT_AVAILABLE]]
        p.set_function('DATA', lambda: data)
        for ignore, values in (
            (0, [1, 0, '', 0, False, error.NOT_AVAILABLE]),
            (1, [1, '', 0, False, error.NOT_AVAILABLE]),
            (2, [1, 0, '', 0, False]), (3, [1, '', 0, False]),
        ):
            for name in ('TOCOL', 'TOROW'):
                expected = [[value] for value in values] if name == 'TOCOL' else [values]
                expression = name + '(DATA(),' + str(ignore) + ')'
                with self.subTest(expression=expression):
                    self.assertEqual(p.parse(expression), {'result': expected, 'error': None})
                    actual = p.parse(expression)['result']
                    flat = [row[0] for row in actual] if name == 'TOCOL' else actual[0]
                    self.assertIs(flat[-1] if ignore & 2 else flat[-2], False)
        self.assertIsNone(data[0][1])
        self.assertEqual(p.parse('IFERROR(TOROW(DATA()),99)'),
                         {'result': [[1, 0, '', 0, False, 99]], 'error': None})

    def test_vector_arguments_and_empty_results_are_handleable(self):
        p = Parser()
        for name in ('TOCOL', 'TOROW'):
            for args, code in (
                ('{1,2},4', '#VALUE!'), ('{1,2},-1', '#VALUE!'),
                ('{1,2},"bad"', '#VALUE!'), ('{1,2},0,"1"', '#VALUE!'),
                ('{1,2},0,""', '#VALUE!'), ('{1,2},0," true "', '#VALUE!'),
                ('{1,2},#N/A', '#N/A'), ('{1,2},0,#DIV/0!', '#DIV/0!'),
                ('#N/A,2', '#N/A'), ('{#N/A},2', '#CALC!'), ('NULL,1', '#CALC!'),
            ):
                expression = name + '(' + args + ')'
                with self.subTest(expression=expression):
                    self.assertEqual(p.parse(expression), {'result': None, 'error': code})
                    self.assertEqual(p.parse('IFERROR(' + expression + ',99)'),
                                     {'result': 99, 'error': None})
                    expected = {'result': 77, 'error': None} if code == '#N/A' else {'result': None, 'error': code}
                    self.assertEqual(p.parse('IFNA(' + expression + ',77)'), expected)
            for suffix in (',-0.5', ',3.9', ',"2"', ',NULL,NULL', ',TRUE()'):
                expected = [[1], [2]] if name == 'TOCOL' else [[1, 2]]
                self.assertEqual(p.parse(name + '({1,2}' + suffix + ')'),
                                 {'result': expected, 'error': None})
            for expression in (name + '()', name + '({1},0,FALSE(),1)'):
                self.assertEqual(p.parse(expression), {'result': None, 'error': '#ERROR!'})
        self.assertEqual(p.parse('TOCOL({1,2;3,4},0,"TRUE")'),
                         {'result': [[1], [3], [2], [4]], 'error': None})
        self.assertIs(error.from_message('#CALC!'), error.CALC)
        self.assertEqual(p.parse('IFERROR(#CALC!,99)'), {'result': 99, 'error': None})

    def test_array_functions_handle_callbacks_tuples_ranges_and_invalid_shapes(self):
        p = Parser()
        for data in ([1, 2, 1], (1, 2, 1), [[1], [2], [1]], ((1,), (2,), (1,))):
            original = copy.deepcopy(data)
            p.set_function('DATA', lambda data=data: data)
            for name, expected in (('TOCOL', [[1], [2], [1]]),
                                   ('TOROW', [[1, 2, 1]]), ('UNIQUE', [[1], [2]])):
                self.assertEqual(p.parse(name + '(DATA())'), {'result': expected, 'error': None})
            self.assertEqual(data, original)
        p.on('callRangeValue', lambda start, end, set_value: set_value([[1, 2], [3, 4]]))
        self.assertEqual(p.parse('TOCOL(A1:B2)'), {'result': [[1], [2], [3], [4]], 'error': None})
        for data in ([[1], [2, 3]], [1, [2]], [[[1]]]):
            p.set_function('DATA', lambda data=data: data)
            for name in ('TOCOL', 'TOROW', 'UNIQUE'):
                self.assertEqual(p.parse(name + '(DATA())'), {'result': None, 'error': '#VALUE!'})
        for data in ([], (), [[]]):
            p.set_function('DATA', lambda data=data: data)
            for name in ('TOCOL', 'TOROW', 'UNIQUE'):
                self.assertEqual(p.parse(name + '(DATA())'), {'result': None, 'error': '#CALC!'})

    def test_unique_rows_columns_and_exactly_once_preserve_first_occurrence(self):
        p = Parser()
        for expression, expected in (
            ('UNIQUE({1;2;1;3})', [[1], [2], [3]]),
            ('UNIQUE({1,2;1,2;3,4})', [[1, 2], [3, 4]]),
            ('UNIQUE({1,1,2;3,3,4},TRUE())', [[1, 2], [3, 4]]),
            ('UNIQUE({1;2;1;3},FALSE(),TRUE())', [[2], [3]]),
            ('UNIQUE({1,1,2;3,3,4},TRUE(),TRUE())', [[2], [4]]),
            ('UNIQUE({1;2;1},TRUE())', [[1], [2], [1]]),
            ('UNIQUE({"a";"A";"b"})', [['a'], ['b']]),
            ('UNIQUE(7)', [[7]]),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), {'result': expected, 'error': None})
        self.assertEqual(p.parse('UNIQUE({1;1},FALSE(),TRUE())'),
                         {'result': None, 'error': '#CALC!'})
        for expression, code in (('UNIQUE(#N/A)', '#N/A'),
                                  ('UNIQUE({1},"1")', '#VALUE!'),
                                  ('UNIQUE({1},FALSE(),#DIV/0!)', '#DIV/0!')):
            self.assertEqual(p.parse(expression), {'result': None, 'error': code})
            self.assertEqual(p.parse('IFERROR(' + expression + ',99)'), {'result': 99, 'error': None})

    def test_unique_unicode_comparison_preserves_first_spelling(self):
        p = Parser()
        for left, right, equal in (
            ('ß', 'SS', True), ('ß', 'ẞ', True), ('ﬀ', 'FF', True),
            ('ı', 'I', False), ('K', 'K', True), ('é', 'É', True),
            ('ſ', 'S', True),
        ):
            for by_col in (False, True):
                values = [[left, right]] if by_col else [[left], [right]]
                expected = [[left]] if equal else values
                p.set_function('DATA', lambda values=values: values)
                expression = 'UNIQUE(DATA(),' + ('TRUE()' if by_col else 'FALSE()')
                with self.subTest(left=left, right=right, by_col=by_col):
                    self.assertEqual(p.parse(expression + ')'), {'result': expected, 'error': None})
                    once = ({'result': None, 'error': '#CALC!'} if equal
                            else {'result': values, 'error': None})
                    self.assertEqual(p.parse(expression + ',TRUE())'), once)

    def test_unique_keeps_blank_number_text_boolean_and_error_categories(self):
        p = Parser()
        data = [None, 0, '', 1, True, '1', 'a', 'A', False,
                error.NOT_AVAILABLE, error.NOT_AVAILABLE, error.DIV_ZERO, None, 0, ' ']
        p.set_function('DATA', lambda: data)
        expected = [[0], [0], [''], [1], [True], ['1'], ['a'], [False],
                    [error.NOT_AVAILABLE], [error.DIV_ZERO], [' ']]
        actual = p.parse('UNIQUE(DATA())')
        self.assertEqual(actual, {'result': expected, 'error': None})
        self.assertIs(actual['result'][4][0], True)
        self.assertIs(actual['result'][7][0], False)
        self.assertEqual(p.parse('UNIQUE(DATA(),FALSE(),TRUE())'),
                         {'result': [[''], [1], [True], ['1'], [False], [error.DIV_ZERO], [' ']], 'error': None})
        self.assertIsNone(data[0])
        self.assertEqual(p.parse('IFNA(UNIQUE({#N/A;#N/A;#DIV/0!}),77)'),
                         {'result': [[77], [error.DIV_ZERO]], 'error': None})

    def test_array_functions_preserve_dates_and_normalize_averageif_inputs(self):
        p = Parser()
        day = datetime.datetime(2025, 1, 1)
        p.set_function('DATES', lambda: [[day, day]])
        self.assertEqual(p.parse('TOCOL(DATES())'), {'result': [[day], [day]], 'error': None})
        self.assertEqual(p.parse('UNIQUE({DATE(2025,1,1),45658},TRUE())'),
                         {'result': [[day]], 'error': None})
        self.assertEqual(p.parse('AVERAGEIF(TOCOL({1,2,3}),">0",TOCOL({10;20;30}))'),
                         {'result': 20, 'error': None})
        self.assertEqual(p.parse('AVERAGEIF(TOROW({1;2;3}),">1",TOROW({10,20,30}))'),
                         {'result': 25, 'error': None})

    def test_array_functions_respect_vector_size_limits(self):
        with mock.patch.object(utils, 'scan_array', side_effect=AssertionError('Should not scan')):
            self.assertIs(formulas.get_for('TOCOL')([0] * 1048577), error.NUM)
            self.assertIs(formulas.get_for('TOROW')([0] * 16385), error.NUM)
        self.assertEqual(formulas.get_for('TOROW')([None] * 16385 + [7], ignore=1), [[7]])
        p = Parser()
        p.set_function('WIDE', lambda: [[0] * 16385])
        self.assertEqual(p.parse('IFERROR(TOROW(WIDE()),99)'), {'result': 99, 'error': None})
        self.assertEqual(p.parse('UNIQUE(WIDE())'), {'result': None, 'error': '#NUM!'})
        self.assertEqual(p.parse('UNIQUE(WIDE(),TRUE())'), {'result': [[0]], 'error': None})

    def test_rows_counts_outer_entries(self):
        p = Parser()
        cases = [
            (['Alice', 'Bob'], 2),
            (['Alice', None, ''], 3),
            ([0, False, error.DIV_ZERO], 3),
            ([], 0),
            ([[1, 2, 3]], 1),
            ([[1], [2], [3]], 3),
            ([[1, 2], [3, 4]], 2),
            ((1, None, 3), 3),
            ((), 0),
            ([[1], [2, 3]], 2),
        ]
        for values, expected in cases:
            p.set_function('DATA', lambda values=values: values)
            for name in ('ROWS', 'rows', 'rOwS'):
                with self.subTest(values=values, function=name):
                    self.assertEqual(p.parse(name + '(DATA())'),
                                     {'result': expected, 'error': None})
        self.assertTrue(callable(formulas.get_for('ROWS')))

    def test_rows_invalid_inputs_and_argument_counts(self):
        p = Parser()
        for value in (None, 7, False, 'text'):
            with self.subTest(value=value):
                p.set_function('DATA', lambda value=value: value)
                self.assertEqual(p.parse('ROWS(DATA())'),
                                 {'result': None, 'error': '#VALUE!'})
        for expression in ('ROWS()', 'ROWS(1,2)'):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression),
                                 {'result': None, 'error': '#N/A'})
        self.assertEqual(p.parse('IFERROR(ROWS(7),99)'),
                         {'result': 99, 'error': None})

    def test_rows_preserves_direct_errors_for_handlers(self):
        p = Parser()
        p.set_function('ERR', lambda: error.DIV_ZERO)
        for expression, result, code in [
            ('ROWS(ERR())', None, '#DIV/0!'),
            ('IFERROR(ROWS(ERR()),99)', 99, None),
            ('IFNA(ROWS(ERR()),77)', None, '#DIV/0!'),
            ('IFNA(ROWS(NA()),77)', 77, None),
        ]:
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression),
                                 {'result': result, 'error': code})

    def test_rows_counts_range_rows_and_two_dimensional_literals(self):
        p = Parser()
        p.on('callRangeValue', lambda start, end, set_value:
             set_value([[None, 1], [error.DIV_ZERO, False], ['', None]]))
        self.assertEqual(p.parse('ROWS(A1:B3)'),
                         {'result': 3, 'error': None})
        self.assertEqual(p.parse('ROWS({1,2,3;4,5,6})'),
                         {'result': 2, 'error': None})

    def test_choose(self):
        p = Parser(debug=True)
        ret = p.parse('CHOOSE(1,1,3)')
        self.assertEqual(ret['result'], 1)
        self.assertEqual(ret['error'], None)
        ret = p.parse('CHOOSE(2,1,3)')
        self.assertEqual(ret['result'], 3)
        self.assertEqual(ret['error'], None)
        ret = p.parse('CHOOSE(255,1,3)')
        self.assertEqual(ret['result'], None)
        self.assertEqual(ret['error'], '#VALUE!')
        ret = p.parse('CHOOSE(3,1,3)')
        self.assertEqual(ret['result'], None)
        self.assertEqual(ret['error'], '#VALUE!')
        ret = p.parse('CHOOSE(1)')
        self.assertEqual(ret['result'], None)
        self.assertEqual(ret['error'], '#N/A')

    def test_choose_preserves_selector_and_selected_errors(self):
        p = Parser()
        for source_error in (error.DIV_ZERO, error.NOT_AVAILABLE, error.NUM):
            p.set_function('ERR', lambda value=source_error: value)
            for source in (str(source_error), 'ERR()'):
                for args in (source + ',10,20', '1,' + source + ',20',
                             '2,10,' + source):
                    expression = 'CHOOSE(' + args + ')'
                    with self.subTest(expression=expression, error=str(source_error)):
                        self.assertEqual(p.parse(expression),
                                         {'result': None, 'error': str(source_error)})
                        self.assertEqual(p.parse('IFERROR(' + expression + ',99)'),
                                         {'result': 99, 'error': None})
                        expected = ({'result': 77, 'error': None}
                                    if source_error is error.NOT_AVAILABLE
                                    else {'result': None, 'error': str(source_error)})
                        self.assertEqual(p.parse('IFNA(' + expression + ',77)'), expected)

    def test_choose_ignores_unselected_errors_and_preserves_validation(self):
        p = Parser()
        for expression, result, code in (
            ('CHOOSE(1,10,#DIV/0!)', 10, None),
            ('CHOOSE(2,#N/A,20)', 20, None),
            ('CHOOSE(#NUM!,#N/A,20)', None, '#NUM!'),
            ('CHOOSE(1,0,#N/A)', 0, None),
            ('CHOOSE(1,FALSE(),#N/A)', False, None),
            ('CHOOSE(1,"#N/A",#DIV/0!)', '#N/A', None),
            ('CHOOSE(0,10,20)', None, '#VALUE!'),
            ('CHOOSE(3,10,20)', None, '#VALUE!'),
            ('CHOOSE()', None, '#N/A'),
            ('CHOOSE(1)', None, '#N/A'),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), {'result': result, 'error': code})

    def test_xlookup_exact_matches_and_fallbacks(self):
        p = Parser()
        p.set_function('KEYS', lambda: ('a', None, ''))
        p.set_function('VALUES', lambda: (10, 20, 30))
        for expression, expected in (
            ('XLOOKUP("B",{"a";"b"},{10;20})', 20),
            ('XLOOKUP(1,{"1";1},{10;20})', 10),
            ('XLOOKUP("1",{1;"1"},{10;20})', 10),
            ('XLOOKUP(1,{TRUE;"1.0";1},{10;20;30})', 20),
            ('XLOOKUP("NaN",{"nan";1},{10;20})', 10),
            ('XLOOKUP(TRUE(),{1;TRUE},{10;20})', 20),
            ('XLOOKUP("a*",{"alpha";"a*"},{10;20})', 20),
            ('XLOOKUP(2,{#DIV/0!;2},{10;20},99)', 20),
            ('XLOOKUP(2,{1;2},{10;20},#DIV/0!)', 20),
            ('XLOOKUP(3,{1;2},{10;20},"")', ''),
            ('XLOOKUP(3,{1;2},{10;20},0)', 0),
            ('XLOOKUP(,KEYS(),VALUES())', 20),
            ('XLOOKUP("",KEYS(),VALUES())', 30),
            ('XLOOKUP(DATE(2024,1,1),{45292;45293},{NULL;20})', 0),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), {'result': expected, 'error': None})
        for expression, code in (
            ('XLOOKUP(2,{1;2},{10;#N/A},99)', '#N/A'),
            ('XLOOKUP(3,{1;2},{10;20},,0)', '#N/A'),
            ('XLOOKUP(3,{1;2},{10;20},#DIV/0!)', '#DIV/0!'),
            ('XLOOKUP(2,{1;2},{10,20})', '#VALUE!'),
            ('XLOOKUP(2,{1,2;3,4},{10;20})', '#VALUE!'),
            ('XLOOKUP(2,{1;2},{10;20},99,4)', '#VALUE!'),
            ('XLOOKUP(2,{1;2},{10;20},99,0,0)', '#VALUE!'),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), {'result': None, 'error': code})

    def test_xlookup_match_and_search_modes(self):
        p = Parser()
        for expression, expected in (
            ('XLOOKUP(2,{2;2;3},{10;20;30})', 10),
            ('XLOOKUP(2,{2;2;3},{10;20;30},,0,-1)', 20),
            ('XLOOKUP(5,{6;2;4;1},{60;20;40;10},99,-1)', 40),
            ('XLOOKUP(5,{6;2;4;1},{60;20;40;10},99,1)', 60),
            ('XLOOKUP(5,{2;2;6},{10;20;30},99,-1,-1)', 20),
            ('XLOOKUP(2,{1;2;2;2;3},{10;20;30;40;50},99,0,2)', 20),
            ('XLOOKUP(2,{3;2;2;2;1},{10;20;30;40;50},99,0,-2)', 40),
            ('XLOOKUP(5,{1;2;2;2;6},{10;20;30;40;50},99,-1,2)', 40),
            ('XLOOKUP(5,{6;2;2;2;1},{10;20;30;40;50},99,-1,-2)', 20),
            ('XLOOKUP(5,{6;4;2},{60;40;20},99,1,-2)', 60),
            ('XLOOKUP("5",{1;"4";6},{10;40;60},99,-1,2)', 40),
            ('XLOOKUP("2",{"1";"2";"10"},{10;20;30},99,0,2)', 20),
            ('XLOOKUP("2",{"10";"2";"1"},{30;20;10},99,0,-2)', 20),
            ('XLOOKUP("a~?",{"a?";"ab"},{10;20},99,2)', 10),
            ('XLOOKUP("a*",{"alpha";"apple"},{10;20},99,2,-1)', 20),
            ('XLOOKUP("1*",{1;"12"},{10;20},99,2)', 20),
            ('XLOOKUP("ph",{"alfa";"alpha"},{10;20},99,3)', 20),
            ('XLOOKUP("ALP",{"alfa";"alpha"},{10;20},99,3)', 99),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), {'result': expected, 'error': None})
        for expression in (
            ('XLOOKUP("a*",{"alpha"},{10},99,2,2)'),
            ('XLOOKUP("[",{"alpha"},{10},99,3)'),
            ('XLOOKUP("a{4294967296}",{"a"},{1},99,3)'),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), {'result': None, 'error': '#VALUE!'})

        self.assertEqual(p.parse('IFERROR(XLOOKUP("a{4294967296}",{"a"},{1},99,3),17)'),
                         {'result': 17, 'error': None})

    def test_xlookup_returns_rows_columns_and_array_of_matches(self):
        p = Parser().set_function('KEYS', lambda: (1, 2))
        for expression, expected in (
            ('XLOOKUP(2,KEYS(),{10,11;20,21})', [[20, 21]]),
            ('XLOOKUP(2,{1,2},{10,20;11,21})', [[20], [21]]),
            ('XLOOKUP(1,{1},{10;20})', [[10], [20]]),
            ('XLOOKUP(9,{1},{10},{99,100})', [[99, 100]]),
            ('XLOOKUP({2;1;3},KEYS(),{10,11;20,21},99)', [[20], [10], [99]]),
            ('IFNA(XLOOKUP({2,3;#N/A,1},KEYS(),{10;20}),99)', [[20, 99], [99, 10]]),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), {'result': expected, 'error': None})

    def test_match(self):
        p = Parser(debug=True)
        ret = p.parse('MATCH(39,{25,38,40,41},1)')
        self.assertEqual(ret['result'], 2)
        self.assertEqual(ret['error'], None)
        ret = p.parse('MATCH("f?o",{"eee","aaa","foa","foo"},0)')
        self.assertEqual(ret['result'], 4)
        self.assertEqual(ret['error'], None)
        ret = p.parse('MATCH(39,{25,38,40,41},-1)')
        self.assertEqual(ret['result'], 3)
        self.assertEqual(ret['error'], None)

    def test_match_compares_dates_and_serials_in_all_modes(self):
        p = Parser()
        p.set_function('DAYVAL', lambda: datetime.date(2024, 7, 2))
        p.set_function('STAMP', lambda: datetime.datetime(
            2024, 7, 2, 12, tzinfo=datetime.timezone(datetime.timedelta(hours=2))))
        p.set_function('EPOCH', lambda: datetime.date(1899, 12, 31))
        for expression, expected in (
            ('MATCH(DATE(2024,7,2),{45475},0)', 1),
            ('MATCH(45475,{45474;DAYVAL()},0)', 2),
            ('MATCH(STAMP(),{45475;45475.5},0)', 2),
            ('MATCH(45475.5,{DAYVAL();STAMP()},0)', 2),
            ('MATCH(DATE(2024,7,2),{45474;45475;45476},1)', 2),
            ('MATCH(DATE(2024,7,2),{45476;45475;45474},-1)', 2),
            ('MATCH(DATE(2024,7,2),{45473;45474;45476},1)', 2),
            ('MATCH(DATE(2024,7,2),{45477;45476;45474},-1)', 2),
            ('MATCH(45475.75,{#N/A;DAYVAL();STAMP();45476},1)', 3),
            ('MATCH(45475.25,{45476;STAMP();DAYVAL()},-1)', 2),
            ('MATCH(-0.5,{EPOCH();-1},-1)', 1),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), {'result': expected, 'error': None})

        self.assertEqual(p.parse('MATCH(DATE(2024,7,2),{"2024-07-02"},0)'),
                         {'result': None, 'error': '#N/A'})

    def test_match_text_patterns_ignore_case_and_preserve_path_separators(self):
        p = Parser()
        p.set_function('DATA', lambda: [r'files\a.txt', 'FILES/B.TXT'])
        for pattern, expected in ((r'FILES\*.TXT', 1), ('files/*.txt', 2)):
            expression = 'MATCH("' + pattern + '",DATA(),0)'
            with self.subTest(pattern=pattern):
                self.assertEqual(p.parse(expression), {'result': expected, 'error': None})

    def test_match_exact_wildcards_honor_tilde_escapes(self):
        p = Parser()
        for expression, expected in (
            ('MATCH("~?",{"Z";"?"},0)', 2),
            ('MATCH("a~*b",{"a~xb";"a*b"},0)', 2),
            ('MATCH("~~",{"~~";"~"},0)', 2),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), {'result': expected, 'error': None})

    def test_match_preserves_direct_error_arguments(self):
        p = Parser()
        for source_error in (error.DIV_ZERO, error.NOT_AVAILABLE, error.NUM):
            p.set_function('ERR', lambda value=source_error: value)
            for source in (str(source_error), 'ERR()'):
                for args in (source + ',{1,2}', '1,' + source,
                             source + ',{1,2},0', '1,' + source + ',0',
                             '1,{1,2},' + source):
                    expression = 'MATCH(' + args + ')'
                    with self.subTest(expression=expression, error=str(source_error)):
                        self.assertEqual(p.parse(expression),
                                         {'result': None, 'error': str(source_error)})
                        self.assertEqual(p.parse('IFERROR(' + expression + ',99)'),
                                         {'result': 99, 'error': None})
                        expected = ({'result': 77, 'error': None}
                                    if source_error is error.NOT_AVAILABLE
                                    else {'result': None, 'error': str(source_error)})
                        self.assertEqual(p.parse('IFNA(' + expression + ',77)'), expected)

    def test_match_preserves_error_order_without_rejecting_whole_vectors(self):
        p = Parser()
        for expression, result, code in (
            ('MATCH(#DIV/0!,#N/A,0)', None, '#DIV/0!'),
            ('MATCH(1,#NUM!,#DIV/0!)', None, '#NUM!'),
            ('MATCH(#N/A,{1,2},#DIV/0!)', None, '#N/A'),
            ('MATCH("#N/A",{"text","#N/A"},0)', 2, None),
            ('MATCH(3,{1,2},0)', None, '#N/A'),
            ('IFNA(MATCH(3,{1,2},0),77)', 77, None),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), {'result': result, 'error': code})
        for values in ([1, error.DIV_ZERO], [[1, error.DIV_ZERO]],
                       [[1], [error.DIV_ZERO]]):
            p.set_function('DATA', lambda values=values: values)
            for match_type in (-1, 0, 1):
                expression = 'MATCH(1,DATA(),' + str(match_type) + ')'
                with self.subTest(values=values, expression=expression):
                    self.assertEqual(p.parse(expression), {'result': 1, 'error': None})

    def test_match_skips_error_cells_in_exact_searches(self):
        p = Parser()
        for source_error in (error.NOT_AVAILABLE, error.DIV_ZERO, error.NUM):
            for vector, target, expected in (
                ([source_error, 'Beta'], '"b*"', 2),
                (['a', source_error, 'b'], '"b"', 3),
                ([source_error, 2], '2', 2),
                ([1, source_error, 3], '3', 3),
            ):
                for values in (vector, [vector], [[item] for item in vector]):
                    p.set_function('DATA', lambda values=values: values)
                    expression = 'MATCH(' + target + ',DATA(),0)'
                    with self.subTest(values=values, expression=expression):
                        for formula in (expression, 'IFERROR(' + expression + ',99)',
                                        'IFNA(' + expression + ',77)'):
                            self.assertEqual(p.parse(formula), {'result': expected, 'error': None})

    def test_match_exact_search_preserves_positions_in_mixed_vectors(self):
        p = Parser()
        for vector, target, expected in (
            ([1, 'b'], 'b', 2),
            ([1, '1'], '1', 1),
            (['a', 2, None, 'b', 'B'], 'B', 4),
            ([None, True, 1.5, datetime.date(2025, 1, 1), error.DIV_ZERO, 'Beta', 'BETA'],
             'b*', 6),
        ):
            for values in (vector, [vector], [[value] for value in vector]):
                p.set_function('DATA', lambda values=values: values)
                expression = 'MATCH("' + target + '",DATA(),0)'
                with self.subTest(values=values, target=target):
                    self.assertEqual(p.parse(expression), {'result': expected, 'error': None})
                    self.assertEqual(p.parse('IFERROR(' + expression + ',99)'),
                                     {'result': expected, 'error': None})
        self.assertEqual(p.parse('MATCH("b",{1,"b"},0)'),
                         {'result': 2, 'error': None})

    def test_match_exact_text_returns_na_when_only_nontext_candidates_remain(self):
        p = Parser()
        vector = [2, None, False, error.DIV_ZERO]
        for values in (vector, [vector], [[value] for value in vector]):
            p.set_function('DATA', lambda values=values: values)
            for target in ('*', '1', '0', 'missing'):
                expression = 'MATCH("' + target + '",DATA(),0)'
                with self.subTest(values=values, target=target):
                    self.assertEqual(p.parse(expression), {'result': None, 'error': '#N/A'})
                    self.assertEqual(p.parse('IFNA(' + expression + ',77)'),
                                     {'result': 77, 'error': None})
                    self.assertEqual(p.parse('IFERROR(' + expression + ',99)'),
                                     {'result': 99, 'error': None})

    def test_match_exact_search_compares_numeric_text_in_both_directions(self):
        p = Parser()
        for vector, target, expected in (
            ([1, '1'], '1', 1), (['1', 1], '1', 1),
            ([1, '1'], '"1"', 1), (['1', 1], '"1"', 1),
            ([0, '1.0', 1], '1', 2), ([0, 1, '1.0'], '"1.0"', 2),
            (['1e0', 1], '1', 1), (['text', 1], '"1"', 2),
            ([True, '1', 1], '1', 2), ([1, True], 'TRUE()', 2),
            (['NaN', 1], '"NaN"', 1), (['inf', 1], '"inf"', 1),
        ):
            for values in (vector, [vector], [[value] for value in vector]):
                p.set_function('DATA', lambda values=values: values)
                expression = 'MATCH(' + target + ',DATA(),0)'
                with self.subTest(values=values, target=target):
                    self.assertEqual(p.parse(expression), {'result': expected, 'error': None})

    def test_match_skips_error_cells_in_approximate_searches(self):
        p = Parser()
        for source_error in (error.NOT_AVAILABLE, error.DIV_ZERO, error.NUM):
            for vector, target, match_type, expected in (
                ([source_error, 10, 30], '20', ',1', 2),
                ([10, source_error, 30], '20', ',1', 1),
                ([30, source_error, 10], '20', ',-1', 1),
                ([source_error, 30, 10], '20', ',-1', 2),
                (['a', source_error, 'c'], '"b"', ',1', 1),
                (['c', source_error, 'a'], '"b"', ',-1', 1),
                ([source_error, 20], '20', ',1', 2),
                ([source_error, 10, 30], '20', '', 2),
            ):
                for values in (vector, [vector], [[item] for item in vector]):
                    p.set_function('DATA', lambda values=values: values)
                    expression = 'MATCH(' + target + ',DATA()' + match_type + ')'
                    with self.subTest(values=values, expression=expression):
                        self.assertEqual(p.parse(expression), {'result': expected, 'error': None})

    def test_approximate_match_skips_incompatible_values(self):
        p = Parser()
        for expression, expected in (
            ('MATCH(DATE(2024,7,2),{45474;"2024-07-02"},1)', 1),
            ('MATCH(DATE(2024,7,2),{"2024-07-02";45476},-1)', 2),
            ('MATCH(3,{1;"2";"4"},1)', 1),
            ('MATCH("3",{1;"2";"4"},1)', 2),
            ('MATCH(3,{"4";"2";5},-1)', 3),
            ('MATCH("m",{2;"a";"z";TRUE},1)', 2),
            ('MATCH("m",{TRUE;"z";"a";2},-1)', 2),
            ('MATCH(TRUE(),{1;"a";FALSE},1)', 3),
            ('MATCH(FALSE(),{TRUE;"z";5},-1)', 1),
            ('MATCH(0,{-2;NULL;1},1)', 1),
            ('MATCH(0,{2;NULL;-1},-1)', 1),
            ('MATCH(3,{"3"},0)', 1),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), {'result': expected, 'error': None})

        for expression in (
            'MATCH(0,{FALSE;TRUE},1)',
            'MATCH(3,{"2";"4"},1)',
            'MATCH(3,{"4";"2"},-1)',
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), {'result': None, 'error': '#N/A'})
                self.assertEqual(p.parse('IFNA(' + expression + ',99)'),
                                 {'result': 99, 'error': None})

    def test_approximate_match_treats_blank_lookup_as_zero(self):
        p = Parser().set_function('BLANK', lambda: None)
        for expression, expected in (
            ('MATCH(,{0;1},1)', 1),
            ('MATCH(BLANK(),{NULL;0;1},1)', 2),
            ('MATCH(BLANK(),{2;NULL;0;-1},-1)', 3),
            ('MATCH(BLANK(),{-2;NULL;1})', 1),
            ('MATCH(BLANK(),{2;NULL;-1},-1)', 1),
            ('IFNA(MATCH(BLANK(),{NULL;1},1),99)', 99),
            ('MATCH(BLANK(),{NULL;0},0)', 1),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), {'result': expected, 'error': None})

    def test_match_returns_na_when_skipping_errors_leaves_no_match(self):
        p = Parser()
        for vector, target, match_type in (
            ([error.NOT_AVAILABLE, error.DIV_ZERO, error.NUM], '2', -1),
            ([error.NOT_AVAILABLE, error.DIV_ZERO, error.NUM], '2', 0),
            ([error.NOT_AVAILABLE, error.DIV_ZERO, error.NUM], '2', 1),
            (['a', error.DIV_ZERO], '"b"', 0),
            ([error.NUM, 10], '5', 1),
            ([30, error.NUM], '40', -1),
        ):
            for values in (vector, [vector], [[item] for item in vector]):
                p.set_function('DATA', lambda values=values: values)
                expression = 'MATCH(' + target + ',DATA(),' + str(match_type) + ')'
                with self.subTest(values=values, expression=expression):
                    self.assertEqual(p.parse(expression), {'result': None, 'error': '#N/A'})
                    self.assertEqual(p.parse('IFNA(' + expression + ',77)'),
                                     {'result': 77, 'error': None})
                    self.assertEqual(p.parse('IFERROR(' + expression + ',99)'),
                                     {'result': 99, 'error': None})

    def test_match_accepts_flat_row_and_column_vectors(self):
        p = Parser()
        cases = [
            ([1, 2, 3, 4], 'MATCH(3,DATA(),0)', 3),
            ([10, 20, 30], 'MATCH(20,DATA(),0)', 2),
            ([10, 20, 30], 'MATCH(25,DATA(),1)', 2),
            ([10, 20, 30], 'MATCH(25,DATA())', 2),
            ([30, 20, 10], 'MATCH(15,DATA(),-1)', 2),
            (['Alpha', 'Beta', 'Gamma'], 'MATCH("b*",DATA(),0)', 2),
            ([20, 20, 30], 'MATCH(20,DATA(),0)', 1),
            ([20], 'MATCH(20,DATA(),0)', 1),
        ]
        for vector, expression, expected in cases:
            for values in (vector, [vector], [[value] for value in vector]):
                with self.subTest(values=values, expression=expression):
                    p.set_function('DATA', lambda values=values: values)
                    self.assertEqual(p.parse(expression),
                                     {'result': expected, 'error': None})

    def test_match_accepts_single_row_and_column_ranges(self):
        for label, values in [('A1:C1', [[10, 20, 30]]),
                              ('A1:A3', [[10], [20], [30]])]:
            with self.subTest(label=label):
                p = Parser()
                p.on('callRangeValue',
                     lambda start, end, set_value: set_value(values))
                self.assertEqual(p.parse('MATCH(20,' + label + ',0)'),
                                 {'result': 2, 'error': None})

    def test_match_rejects_nonvector_arrays(self):
        p = Parser()
        for values in ([[1, 2], [3, 4]], [[1], [2, 3]],
                       [1, [2]], [[1], 2], [[[1]]], [], [[]]):
            p.set_function('DATA', lambda values=values: values)
            for match_type in (-1, 0, 1):
                expression = 'MATCH(2,DATA(),' + str(match_type) + ')'
                with self.subTest(values=values, match_type=match_type):
                    self.assertEqual(p.parse(expression),
                                     {'result': None, 'error': '#N/A'})
                    self.assertEqual(p.parse('IFNA(' + expression + ',99)'),
                                     {'result': 99, 'error': None})

    def test_index_preserves_direct_error_arguments(self):
        p = Parser()
        valid_args = ['{10,20}', '1', '1', '1']
        for source_error in (error.DIV_ZERO, error.NOT_AVAILABLE, error.NUM):
            p.set_function('ERR', lambda value=source_error: value)
            for position in range(len(valid_args)):
                for source in (str(source_error), 'ERR()'):
                    args = valid_args.copy()
                    args[position] = source
                    expression = 'INDEX(' + ','.join(args) + ')'
                    with self.subTest(expression=expression, error=str(source_error)):
                        self.assertEqual(p.parse(expression),
                                         {'result': None, 'error': str(source_error)})
                        self.assertEqual(p.parse('IFERROR(' + expression + ',99)'),
                                         {'result': 99, 'error': None})
                        expected = ({'result': 77, 'error': None}
                                    if source_error is error.NOT_AVAILABLE
                                    else {'result': None, 'error': str(source_error)})
                        self.assertEqual(p.parse('IFNA(' + expression + ',77)'), expected)

    def test_index_preserves_errors_before_array_validation_and_wrapping(self):
        p = Parser()
        p.set_function('EMPTY', lambda: [])
        for source_error in (error.DIV_ZERO, error.NOT_AVAILABLE, error.NUM):
            for args in (str(source_error) + ',2', str(source_error) + ',,2',
                         str(source_error) + ',0,0', str(source_error) + ',#VALUE!',
                         'NULL,' + str(source_error), 'EMPTY(),' + str(source_error)):
                expression = 'INDEX(' + args + ')'
                with self.subTest(expression=expression):
                    self.assertEqual(p.parse(expression),
                                     {'result': None, 'error': str(source_error)})
                    self.assertEqual(p.parse('IFERROR(' + expression + ',99)'),
                                     {'result': 99, 'error': None})

    def test_index_keeps_selected_array_errors_and_conversion_checks(self):
        p = Parser()
        p.set_function('DATA', lambda: [[error.DIV_ZERO, 20], [30, error.NOT_AVAILABLE]])
        for expression, result, code in (
            ('INDEX(DATA(),1,2)', 20, None),
            ('INDEX(DATA(),2,1)', 30, None),
            ('INDEX(DATA(),1,1)', None, '#DIV/0!'),
            ('INDEX(DATA(),2,2)', None, '#N/A'),
            ('IFERROR(INDEX(DATA(),0,2),99)', [20, 99], None),
            ('IFERROR(INDEX(DATA(),1,0),99)', [99, 20], None),
            ('INDEX({10,20},"2")', 20, None),
            ('INDEX({10,20},"bad")', None, '#VALUE!'),
            ('INDEX({10,20},1,"bad")', None, '#VALUE!'),
        ):
            with self.subTest(expression=expression):
                self.assertEqual(p.parse(expression), {'result': result, 'error': code})

    def test_index_accepts_flat_row_and_column_vectors(self):
        p = Parser()
        for values in ([10, 20, 30], [[10, 20, 30]], [[10], [20], [30]]):
            p.set_function('DATA', lambda values=values: values)
            for expression, expected in [('INDEX(DATA(),2)', 20),
                                          ('INDEX(DATA(),2,)', 20),
                                          ('INDEX(DATA(),0)', [10, 20, 30])]:
                with self.subTest(values=values, expression=expression):
                    self.assertEqual(p.parse(expression),
                                     {'result': expected, 'error': None})

    def test_index_preserves_row_and_column_coordinates(self):
        p = Parser()
        for values, cases in [
            ([[10, 20, 30]], [('INDEX(DATA(),,2)', 20),
                              ('INDEX(DATA(),1,2)', 20),
                              ('INDEX(DATA(),0,2)', [20]),
                              ('INDEX(DATA(),1,0)', [10, 20, 30]),
                              ('IFERROR(INDEX(DATA(),2,1),99)', 99)]),
            ([[10], [20], [30]], [('INDEX(DATA(),2,1)', 20),
                                  ('INDEX(DATA(),,1)', [10, 20, 30]),
                                  ('INDEX(DATA(),0,1)', [10, 20, 30]),
                                  ('INDEX(DATA(),2,0)', [20]),
                                  ('IFERROR(INDEX(DATA(),1,2),99)', 99)]),
            ([[10, 20], [30, 40]], [('INDEX(DATA(),2)', [30, 40]),
                                   ('INDEX(DATA(),,2)', [20, 40]),
                                   ('INDEX(DATA(),2,2)', 40)]),
            ([[20]], [('INDEX(DATA(),1)', 20), ('INDEX(DATA(),,1)', 20)]),
        ]:
            p.set_function('DATA', lambda values=values: values)
            cases.append(('INDEX(DATA(),0,0)', values))
            for expression, expected in cases:
                with self.subTest(values=values, expression=expression):
                    self.assertEqual(p.parse(expression),
                                     {'result': expected, 'error': None})

    def test_index_vector_positions_outside_bounds_return_ref(self):
        p = Parser()
        for values in ([10, 20, 30], [[10, 20, 30]], [[10], [20], [30]], []):
            p.set_function('DATA', lambda values=values: values)
            for indices in ('-1', '4', '-1,1', '1,-1'):
                expression = 'INDEX(DATA(),' + indices + ')'
                with self.subTest(values=values, indices=indices):
                    self.assertEqual(p.parse(expression),
                                     {'result': None, 'error': '#REF!'})
                    self.assertEqual(p.parse('IFERROR(' + expression + ',99)'),
                                     {'result': 99, 'error': None})

    def test_index_accepts_single_row_and_column_ranges(self):
        for label, values in [('A1:C1', [[10, 20, 30]]),
                              ('A1:A3', [[10], [20], [30]])]:
            with self.subTest(label=label):
                p = Parser()
                p.on('callRangeValue',
                     lambda start, end, set_value: set_value(values))
                self.assertEqual(p.parse('INDEX(' + label + ',2)'),
                                 {'result': 20, 'error': None})

    def test_index_vector_selection_preserves_selected_errors(self):
        p = Parser()
        for values in ([error.DIV_ZERO, 20], [[error.DIV_ZERO, 20]],
                       [[error.DIV_ZERO], [20]]):
            with self.subTest(values=values):
                p.set_function('DATA', lambda values=values: values)
                self.assertEqual(p.parse('INDEX(DATA(),2)'),
                                 {'result': 20, 'error': None})
                self.assertEqual(p.parse('INDEX(DATA(),1)'),
                                 {'result': None, 'error': '#DIV/0!'})
                self.assertEqual(p.parse('IFERROR(INDEX(DATA(),1),99)'),
                                 {'result': 99, 'error': None})

    def test_index(self):
        p = Parser(debug=True)
        ret = p.parse('INDEX({25,38,40,41},1)')
        self.assertEqual(ret['result'], 25)
        self.assertEqual(ret['error'], None)
        ret = p.parse('INDEX({1\\2\\3\\4;5\\6\\7\\8};2;1)')
        self.assertEqual(ret['result'], 5)
        self.assertEqual(ret['error'], None)
        ret = p.parse('INDEX({1,2,3,4;5,6,7,8};2;1)')
        self.assertEqual(ret['result'], 5)
        self.assertEqual(ret['error'], None)
        ret = p.parse('INDEX({1;2;3;4};2;2)')
        self.assertEqual(ret['result'], None)
        self.assertEqual(ret['error'], '#REF!')
        ret = p.parse('INDEX({1;2;3;4})')
        self.assertEqual(ret['result'], None)
        self.assertEqual(ret['error'], '#VALUE!')
        ret = p.parse('INDEX({1,2,3;4,5,6};;2)')
        self.assertEqual(ret['result'], [2, 5])
        self.assertEqual(ret['error'], None)
        ret = p.parse('INDEX({1,2,3},,2)')
        self.assertEqual(ret['result'], 2)
        self.assertEqual(ret['error'], None)
        ret = p.parse('SUM(INDEX({1,2,3;4,5,6};0;2))')
        self.assertEqual(ret['result'], 7)
        self.assertEqual(ret['error'], None)
        ret = p.parse('INDEX({1;2;3};2;)')
        self.assertEqual(ret['result'], 2)
        self.assertEqual(ret['error'], None)
        ret = p.parse('INDEX({1,2,3},2,)')
        self.assertEqual(ret['result'], 2)
        self.assertEqual(ret['error'], None)
        ret = p.parse('INDEX({1;2;3};;1/0)')
        self.assertEqual(ret['result'], None)
        self.assertEqual(ret['error'], '#DIV/0!')
        ret = p.parse('INDEX({1;2;3};1/0;)')
        self.assertEqual(ret['result'], None)
        self.assertEqual(ret['error'], '#DIV/0!')
        ret = p.parse('INDEX(1,1,1)')
        self.assertEqual(ret['result'], 1)
        self.assertEqual(ret['error'], None)
        ret = p.parse('INDEX(1,1,2)')
        self.assertEqual(ret['result'], None)
        self.assertEqual(ret['error'], '#REF!')
        ret = p.parse('SUM(INDEX({1,2,3},0,0))')
        self.assertEqual(ret['result'], 6)
        self.assertEqual(ret['error'], None)
        ret = p.parse('INDEX({1}*2,1,1)')
        self.assertEqual(ret['result'], 2)
        self.assertEqual(ret['error'], None)
        ret = p.parse('INDEX({1,2}*2,1,1)')
        self.assertEqual(ret['result'], 2)
        self.assertEqual(ret['error'], None)
