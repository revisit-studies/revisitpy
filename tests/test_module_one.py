import revisitpy.revisitpy as rvt
import unittest
import json
import warnings
from unittest.mock import patch


class TestComponentsAndResponses(unittest.TestCase):
    def test_response_mutations_scan_linearly(self):
        responses = [
            rvt.response(id=f'q{i}', type='shortText', prompt=f'Question {i}')
            for i in range(12)
        ]
        component = rvt.component(type='questionnaire', component_name__='trial').responses(responses)

        with patch.object(rvt, '_unwrap_root_model', wraps=rvt._unwrap_root_model) as unwrap:
            component.edit_response('q11', prompt='Updated')
            self.assertLessEqual(unwrap.call_count, len(responses) + 4)
            unwrap.reset_mock()
            component.response_context(all={'required': True})
            self.assertLessEqual(unwrap.call_count, 2 * len(responses))

        self.assertIs(component.get_response('q0'), responses[0])
        self.assertIsNot(component.get_response('q11'), responses[-1])
        serialized = json.loads(str(component))['response']
        self.assertEqual([row['id'] for row in serialized], [f'q{i}' for i in range(12)])
        self.assertEqual(serialized[-1]['prompt'], 'Updated')
        self.assertTrue(all(row['required'] for row in serialized))

    def test_response_context_keeps_distinct_responses_with_the_same_id(self):
        responses = [
            rvt.response(id='q', type='shortText', prompt='First'),
            rvt.response(id='q', type='shortText', prompt='Second'),
        ]
        component = rvt.component(type='questionnaire', component_name__='trial').responses(responses)
        component.response_context(all={'required': True})

        self.assertIs(component.get_response('q'), responses[0])
        serialized = json.loads(str(component))['response']
        self.assertEqual([row['prompt'] for row in serialized], ['First', 'Second'])
        self.assertTrue(all(row['required'] for row in serialized))

    def test_response_mutations_and_constructor_helpers_keep_valid_json(self):
        from revisitpy import models

        for response_type in ('shortText', 'matrix-radio', 'matrix-checkbox'):
            with self.subTest(response_type=response_type):
                kwargs = {'id': 'q', 'type': response_type, 'prompt': 'Question'}
                if response_type.startswith('matrix-'):
                    kwargs.update(answerOptions='likely5', questionOptions=['One'])
                response = rvt.response(**kwargs)
                for constructor in (True, False):
                    component = rvt.component(type='questionnaire', component_name__='trial',
                                              response=[response] if constructor else [])
                    if not constructor:
                        component.responses([response])
                    self.assertEqual(component.get_response('q').get('id'), 'q')
                    component.get_response('q').set(prompt='Through getter')
                    self.assertEqual(json.loads(str(component))['response'][0]['prompt'], 'Through getter')
                    component.edit_response('q', prompt='Updated')
                    component.edit_response('q', prompt='Updated again')
                    component.response_context(all={'required': True})
                    component.response_context(**{response_type: {'required': True}})
                    with warnings.catch_warnings():
                        warnings.filterwarnings('error', message='Pydantic serializer warnings:.*')
                        serialized = json.loads(str(component))
                    self.assertEqual(serialized['response'][0]['prompt'], 'Updated again')
                    self.assertTrue(serialized['response'][0]['required'])
                    self.assertNotIn('root', serialized['response'][0])
                    models.IndividualComponent.model_validate_json(str(component))

    def test_markdown_component(self):
        comp_one = rvt.component(
                    type='markdown',
                    path='./assets/test-path',
                    response=[],
                    component_name__='Base_Test'
                )

        self.assertEqual(
            json.loads(comp_one.__str__()),
            {
                'path': './assets/test-path',
                'response': [],
                'type': 'markdown'
            }
        )

    def test_response_getter(self):
        comp_two = rvt.component(
            type='questionnaire',
            response=[],
            component_name__='Base_Test'
        ).responses([
            rvt.response(
                id='first-response',
                type='matrix-checkbox',
                answerOptions='likely7',
                required=True,
                prompt='Fake Prompt',
                questionOptions=[
                    'Question One',
                    'Question Two',
                    'Question Three'
                ]
            )
        ])

        response_one = comp_two.get_response(id='first-response')

        self.assertEqual(
            json.loads(response_one.__str__()),
            {'answerOptions': 'likely7', 'id': 'first-response', 'prompt': 'Fake Prompt', 'questionOptions': ['Question One', 'Question Two', 'Question Three'], 'required': True, 'type': 'matrix-checkbox'}
        )

    def test_response_get_set_and_clone(self):
        for response_type in ('matrix-checkbox', 'matrix-radio', 'shortText'):
            with self.subTest(response_type=response_type):
                kwargs = dict(
                    id='response', type=response_type, prompt='Original', required=True
                )
                if response_type.startswith('matrix-'):
                    kwargs.update(answerOptions='likely7', questionOptions=['Question'])
                response = rvt.response(**kwargs)

                self.assertEqual(response.get('id'), 'response')
                self.assertEqual(response.get('name'), 'response')
                self.assertEqual(response.get('type'), response_type)
                self.assertIs(response.set(prompt='Updated'), response)
                self.assertEqual(response.get('prompt'), 'Updated')
                self.assertEqual(response.get('id'), 'response')
                # Repeated validation must retain the concrete response model.
                response.set(required=False)
                self.assertFalse(response.get('required'))

                clone = response.clone()
                self.assertEqual(json.loads(str(clone)), json.loads(str(response)))
                self.assertIsNot(clone.root, response.root)
                clone.set(id='clone', prompt='Clone')
                self.assertEqual(clone.get('id'), 'clone')
                self.assertEqual(response.get('id'), 'response')
                self.assertEqual(response.get('prompt'), 'Updated')

                component = rvt.component(
                    type='questionnaire', response=[], component_name__='test'
                ).responses([response, clone])
                self.assertIs(component.get_response('response'), response)
                self.assertIs(component.get_response('clone'), clone)


class TestConfigGeneration(unittest.TestCase):
    def test_generated_config_matches_json(self):
        # Load the reference config
        with open("tests/config.json", "r") as f:
            reference_config = json.load(f)

        # Generate the config using revisitpy
        study_metadata = rvt.studyMetadata(**reference_config["studyMetadata"])
        ui_config = rvt.uiConfig(**reference_config["uiConfig"])

        # Build components
        components = {}
        for name, comp in reference_config["components"].items():
            responses = [
                rvt.response(**resp) for resp in comp.get("response", [])
            ]
            component = rvt.component(
                **{k: v for k, v in comp.items() if k != "response"},
                response=responses,
                component_name__=name
            )
            components[name] = component

        # Build sequence, replacing names with actual component objects
        sequence_components = [
            components[name] if name in components else name
            for name in reference_config["sequence"]["components"]
        ]
        sequence = rvt.sequence(
            order=reference_config["sequence"]["order"],
            components=[
                components["introduction"],
                components["consent"],
                "$vlat.se.full",
                components["survey"],
            ]
        )

        # Build the study config
        study_config = rvt.studyConfig(
            schema=reference_config["$schema"],
            studyMetadata=study_metadata,
            uiConfig=ui_config,
            importedLibraries=reference_config["importedLibraries"],
            components=list(components.values()),
            sequence=sequence
        )

        # Compare the generated config to the reference
        generated_json = json.loads(study_config.__str__())
        self.assertEqual(generated_json["$schema"], reference_config["$schema"])
        self.assertEqual(generated_json["studyMetadata"], reference_config["studyMetadata"])
        self.assertEqual(generated_json["uiConfig"], reference_config["uiConfig"])
        self.assertEqual(generated_json["importedLibraries"], reference_config["importedLibraries"])
        self.assertEqual(generated_json["components"], reference_config["components"])
        self.assertEqual(generated_json["sequence"], reference_config["sequence"])

        response = rvt.response(type='shortText', id='q', prompt='Question')
        component = rvt.component(type='questionnaire', component_name__='trial', response=[]).responses([response])
        component.edit_response('q', prompt='Changed')
        study = rvt.studyConfig(
            schema=reference_config['$schema'], studyMetadata=study_metadata, uiConfig=ui_config,
            importedLibraries=reference_config['importedLibraries'], components=[component],
            sequence=rvt.sequence(order='fixed', components=[component]),
        )
        study_json = str(study)
        self.assertEqual(json.loads(study_json)['components']['trial']['response'][0]['prompt'], 'Changed')
        rvt.rvt_models.StudyConfig.model_validate_json(study_json)

if __name__ == "__main__":
    unittest.main()
